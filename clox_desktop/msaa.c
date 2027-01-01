// Microsoft Active Accessibility, OBJID_CLIENT. Simple child IDs are indexes
// into the last complete Blood snapshot. COM calls run on the window thread.
#define COBJMACROS
#include <windows.h>
#include <oleacc.h>
#include <commctrl.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>

typedef struct {
    BSTR name, value;
    LONG role, state, anchor, caret;
} Child;

typedef struct {
    Child *items;
    LONG count, capacity, focus, selected;
    bool failed;
} Snapshot;

static Snapshot current, pending;
static HWND window;
static bool active, enabled, com_initialized;
static LONG refs = 1;

static HRESULT STDMETHODCALLTYPE query(IAccessible *self, REFIID iid, void **out) {
    if (!out) return E_POINTER;
    *out = NULL;
    if (!IsEqualIID(iid, &IID_IUnknown) && !IsEqualIID(iid, &IID_IDispatch) &&
        !IsEqualIID(iid, &IID_IAccessible)) return E_NOINTERFACE;
    IAccessible_AddRef(self);
    *out = self;
    return S_OK;
}

static ULONG STDMETHODCALLTYPE add_ref(IAccessible *self) { return InterlockedIncrement(&refs); }
static ULONG STDMETHODCALLTYPE release(IAccessible *self) { return InterlockedDecrement(&refs); }

static HRESULT STDMETHODCALLTYPE type_count(IAccessible *self, UINT *out) {
    if (!out) return E_POINTER;
    *out = 0;
    return S_OK;
}

static HRESULT STDMETHODCALLTYPE type_info(IAccessible *self, UINT i, LCID locale, ITypeInfo **out) {
    return DISP_E_BADINDEX;
}

static HRESULT STDMETHODCALLTYPE names(IAccessible *self, REFIID iid, LPOLESTR *items, UINT count,
                                       LCID locale, DISPID *out) {
    return DISP_E_UNKNOWNNAME;
}

static HRESULT STDMETHODCALLTYPE invoke(IAccessible *self, DISPID id, REFIID iid, LCID locale,
                                        WORD flags, DISPPARAMS *args, VARIANT *result,
                                        EXCEPINFO *error, UINT *index) {
    return DISP_E_MEMBERNOTFOUND;
}

static Child *lookup(VARIANT id) {
    if (id.vt != VT_I4 || id.lVal < 0 || id.lVal >= current.count) return NULL;
    return &current.items[id.lVal];
}

static HRESULT STDMETHODCALLTYPE parent(IAccessible *self, IDispatch **out) {
    if (!out) return E_POINTER;
    *out = NULL;
    if (!window) return S_FALSE;
    return AccessibleObjectFromWindow(window, OBJID_WINDOW, &IID_IDispatch, (void **)out);
}

static HRESULT STDMETHODCALLTYPE child_count(IAccessible *self, LONG *out) {
    if (!out) return E_POINTER;
    *out = current.count ? current.count - 1 : 0;
    return S_OK;
}

static HRESULT STDMETHODCALLTYPE child(IAccessible *self, VARIANT id, IDispatch **out) {
    if (!out) return E_POINTER;
    *out = NULL;
    return lookup(id) ? S_FALSE : E_INVALIDARG;
}

static HRESULT copy_string(BSTR value, BSTR *out) {
    if (!out) return E_POINTER;
    *out = NULL;
    if (!value) return S_FALSE;
    *out = SysAllocStringLen(value, SysStringLen(value));
    return *out ? S_OK : E_OUTOFMEMORY;
}

static HRESULT STDMETHODCALLTYPE name(IAccessible *self, VARIANT id, BSTR *out) {
    Child *item = lookup(id);
    return item ? copy_string(item->name, out) : E_INVALIDARG;
}

static HRESULT STDMETHODCALLTYPE value(IAccessible *self, VARIANT id, BSTR *out) {
    Child *item = lookup(id);
    return item ? copy_string(item->value, out) : E_INVALIDARG;
}

// MSAA's get_accSelection identifies selected children. Expose the selected
// run itself on text objects in their description, in UTF-16 code units.
static HRESULT STDMETHODCALLTYPE description(IAccessible *self, VARIANT id, BSTR *out) {
    if (!out) return E_POINTER;
    *out = NULL;
    Child *item = lookup(id);
    if (!item) return E_INVALIDARG;
    if (item->anchor == item->caret || !item->value) return S_FALSE;
    LONG begin = min(item->anchor, item->caret);
    LONG end = max(item->anchor, item->caret);
    *out = SysAllocStringLen(item->value + begin, end - begin);
    return *out ? S_OK : E_OUTOFMEMORY;
}

static HRESULT number(VARIANT *out, LONG n) {
    if (!out) return E_POINTER;
    VariantInit(out);
    out->vt = VT_I4;
    out->lVal = n;
    return S_OK;
}

static HRESULT STDMETHODCALLTYPE role(IAccessible *self, VARIANT id, VARIANT *out) {
    Child *item = lookup(id);
    return item ? number(out, item->role) : E_INVALIDARG;
}

static HRESULT STDMETHODCALLTYPE state(IAccessible *self, VARIANT id, VARIANT *out) {
    Child *item = lookup(id);
    if (!item) return E_INVALIDARG;
    LONG mask = item->state;
    if (active && current.focus == id.lVal) mask |= STATE_SYSTEM_FOCUSED;
    return number(out, mask);
}

static HRESULT STDMETHODCALLTYPE no_string(IAccessible *self, VARIANT id, BSTR *out) {
    return copy_string(NULL, out);
}

static HRESULT STDMETHODCALLTYPE no_help(IAccessible *self, BSTR *file, VARIANT id, LONG *topic) {
    if (file) *file = NULL;
    if (topic) *topic = 0;
    return S_FALSE;
}

static HRESULT STDMETHODCALLTYPE focus(IAccessible *self, VARIANT *out) {
    if (!out) return E_POINTER;
    VariantInit(out);
    if (!active || !current.focus) return S_FALSE;
    return number(out, current.focus);
}

static HRESULT STDMETHODCALLTYPE selection(IAccessible *self, VARIANT *out) {
    if (!out) return E_POINTER;
    VariantInit(out);
    return current.selected ? number(out, current.selected) : S_FALSE;
}

static HRESULT STDMETHODCALLTYPE select_item(IAccessible *self, LONG flags, VARIANT id) {
    return DISP_E_MEMBERNOTFOUND;
}

static HRESULT STDMETHODCALLTYPE location(IAccessible *self, LONG *x, LONG *y, LONG *w, LONG *h, VARIANT id) {
    if (!x || !y || !w || !h) return E_POINTER;
    RECT rect;
    if (!window || !lookup(id) || !GetWindowRect(window, &rect)) return E_INVALIDARG;
    *x = rect.left;
    *y = rect.top;
    *w = rect.right - rect.left;
    *h = rect.bottom - rect.top;
    return S_OK;
}

static HRESULT STDMETHODCALLTYPE navigate(IAccessible *self, LONG direction, VARIANT id, VARIANT *out) {
    if (!out) return E_POINTER;
    VariantInit(out);
    if (!lookup(id)) return E_INVALIDARG;
    if (direction == NAVDIR_FIRSTCHILD && id.lVal == 0 && current.count > 1) return number(out, 1);
    if (direction == NAVDIR_LASTCHILD && id.lVal == 0 && current.count > 1) return number(out, current.count - 1);
    if (direction == NAVDIR_NEXT && id.lVal > 0 && id.lVal + 1 < current.count) return number(out, id.lVal + 1);
    if (direction == NAVDIR_PREVIOUS && id.lVal > 1) return number(out, id.lVal - 1);
    return S_FALSE;
}

static HRESULT STDMETHODCALLTYPE hit_test(IAccessible *self, LONG x, LONG y, VARIANT *out) {
    if (!out) return E_POINTER;
    VariantInit(out);
    RECT rect;
    POINT point = {x, y};
    if (!window || !GetWindowRect(window, &rect) || !PtInRect(&rect, point)) return S_FALSE;
    return number(out, CHILDID_SELF);
}

static HRESULT STDMETHODCALLTYPE action(IAccessible *self, VARIANT id) { return DISP_E_MEMBERNOTFOUND; }
static HRESULT STDMETHODCALLTYPE put(IAccessible *self, VARIANT id, BSTR text) { return DISP_E_MEMBERNOTFOUND; }

static IAccessibleVtbl methods = {
    query, add_ref, release, type_count, type_info, names, invoke,
    parent, child_count, child, name, value, description, role, state,
    no_string, no_help, no_string, focus, selection, no_string,
    select_item, location, navigate, hit_test, action, put, put
};
static IAccessible client = { &methods };

static LRESULT CALLBACK messages(HWND hwnd, UINT message, WPARAM wparam, LPARAM lparam,
                                  UINT_PTR id, DWORD_PTR data) {
    if (message == WM_GETOBJECT && (LONG)lparam == OBJID_CLIENT) {
        if (!enabled) {
            enabled = true;
            InvalidateRect(hwnd, NULL, FALSE);
        }
        return LresultFromObject(&IID_IAccessible, wparam, (IUnknown *)&client);
    }
    return DefSubclassProc(hwnd, message, wparam, lparam);
}

static void clear(Snapshot *tree) {
    for (LONG i = 0; i < tree->count; ++i) {
        SysFreeString(tree->items[i].name);
        SysFreeString(tree->items[i].value);
    }
    free(tree->items);
    *tree = (Snapshot){0};
}

bool clox_access_begin(void) {
    if (!window) {
        HWND hwnd = GetActiveWindow();
        if (!hwnd || !SetWindowSubclass(hwnd, messages, 1, 0)) return false;
        window = hwnd;
        active = true;
        com_initialized = SUCCEEDED(CoInitializeEx(NULL, COINIT_APARTMENTTHREADED));
        BOOL reader = FALSE;
        SystemParametersInfoW(SPI_GETSCREENREADER, 0, &reader, 0);
        const char *setting = getenv("CLOX_ACCESSIBILITY");
        enabled = reader || IsWinEventHookInstalled(EVENT_OBJECT_FOCUS) ||
                  (setting && strcmp(setting, "0") != 0);
    }
    return enabled;
}

static int units(const char *utf8, size_t bytes) {
    return bytes ? MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, utf8, (int)bytes, NULL, 0) : 0;
}

static BSTR convert(const char *utf8, size_t bytes) {
    int n = units(utf8, bytes);
    BSTR result = SysAllocStringLen(NULL, n);
    if (n && result) MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, utf8, (int)bytes, result, n);
    return result;
}

void clox_access_node(uint32_t parent_id, uint32_t role_id,
                      const char *label, size_t name_len, const char *text, size_t size,
                      bool focused, bool selected, bool available, uint32_t anchor, uint32_t offset) {
    // Same ordinal order as Blood's AccessRole.
    static const LONG roles[] = {
        ROLE_SYSTEM_CLIENT, ROLE_SYSTEM_WINDOW, ROLE_SYSTEM_PAGETABLIST, ROLE_SYSTEM_PAGETAB,
        ROLE_SYSTEM_TOOLBAR, ROLE_SYSTEM_PUSHBUTTON, ROLE_SYSTEM_TEXT, ROLE_SYSTEM_DOCUMENT,
        ROLE_SYSTEM_LINK, ROLE_SYSTEM_STATICTEXT, ROLE_SYSTEM_STATICTEXT, ROLE_SYSTEM_STATUSBAR,
        ROLE_SYSTEM_CHECKBUTTON, ROLE_SYSTEM_RADIOBUTTON, ROLE_SYSTEM_COMBOBOX, ROLE_SYSTEM_TEXT,
        ROLE_SYSTEM_TEXT
    };
    if (pending.failed) return;
    if (pending.count == pending.capacity) {
        LONG capacity = pending.capacity ? pending.capacity * 2 : 32;
        Child *items = realloc(pending.items, capacity * sizeof(Child));
        if (!items) { pending.failed = true; return; }
        pending.items = items;
        pending.capacity = capacity;
    }
    LONG id = pending.count++;
    Child *item = &pending.items[id];
    *item = (Child){0};
    item->role = roles[role_id];
    if (role_id == 16) item->state |= STATE_SYSTEM_PROTECTED; // AccessRole.Password
    item->name = convert(label, name_len);
    if (!item->name) { pending.failed = true; return; }
    if (item->role == ROLE_SYSTEM_TEXT || item->role == ROLE_SYSTEM_DOCUMENT ||
        item->role == ROLE_SYSTEM_COMBOBOX) {
        item->value = convert(text, size);
        if (!item->value) { pending.failed = true; return; }
        item->anchor = units(text, min(size, anchor));
        item->caret = units(text, min(size, offset));
        if (item->role == ROLE_SYSTEM_DOCUMENT) item->state |= STATE_SYSTEM_READONLY;
    }
    bool toggle = item->role == ROLE_SYSTEM_CHECKBUTTON || item->role == ROLE_SYSTEM_RADIOBUTTON;
    if (!available) item->state |= STATE_SYSTEM_UNAVAILABLE;
    else if (item->role == ROLE_SYSTEM_TEXT || item->role == ROLE_SYSTEM_DOCUMENT ||
             item->role == ROLE_SYSTEM_LINK || item->role == ROLE_SYSTEM_PAGETAB ||
             item->role == ROLE_SYSTEM_COMBOBOX || toggle ||
             item->role == ROLE_SYSTEM_PUSHBUTTON) item->state |= STATE_SYSTEM_FOCUSABLE;
    if (item->role == ROLE_SYSTEM_PAGETAB) item->state |= STATE_SYSTEM_SELECTABLE;
    if (selected && toggle) {
        item->state |= STATE_SYSTEM_CHECKED;
    } else if (selected) {
        pending.selected = id;
        item->state |= STATE_SYSTEM_SELECTED;
    }
    if (focused) pending.focus = id;
}

void clox_access_end(void) {
    if (pending.failed) { clear(&pending); return; }
    Snapshot previous = current;
    current = pending;
    pending = (Snapshot){0};
    if (previous.count != current.count) NotifyWinEvent(EVENT_OBJECT_REORDER, window, OBJID_CLIENT, 0);
    if (current.selected != previous.selected)
        NotifyWinEvent(EVENT_OBJECT_SELECTION, window, OBJID_CLIENT, current.selected);
    // Selecting a radio also unchecks its unfocused peer.
    for (LONG i = 1; i < min(previous.count, current.count); ++i) {
        Child *now = &current.items[i], *old = &previous.items[i];
        if (now->role != old->role) continue;
        if ((now->state ^ old->state) & STATE_SYSTEM_CHECKED)
            NotifyWinEvent(EVENT_OBJECT_STATECHANGE, window, OBJID_CLIENT, i);
        if (now->role == ROLE_SYSTEM_COMBOBOX && wcscmp(now->value, old->value))
            NotifyWinEvent(EVENT_OBJECT_VALUECHANGE, window, OBJID_CLIENT, i);
    }
    LONG id = current.focus;
    if (active && (id != previous.focus || id >= previous.count)) {
        NotifyWinEvent(EVENT_OBJECT_FOCUS, window, OBJID_CLIENT, id);
    } else if (active && id) {
        Child *now = &current.items[id], *old = &previous.items[id];
        if (wcscmp(now->name, old->name))
            NotifyWinEvent(EVENT_OBJECT_NAMECHANGE, window, OBJID_CLIENT, id);
        if (now->role != ROLE_SYSTEM_COMBOBOX && now->value && (!old->value || wcscmp(now->value, old->value)))
            NotifyWinEvent(EVENT_OBJECT_VALUECHANGE, window, OBJID_CLIENT, id);
        if (now->anchor != old->anchor || now->caret != old->caret)
            NotifyWinEvent(EVENT_OBJECT_TEXTSELECTIONCHANGED, window, OBJID_CLIENT, id);
    }
    clear(&previous);
}

void clox_access_active(bool gained) {
    active = gained;
    if (gained && current.focus) NotifyWinEvent(EVENT_OBJECT_FOCUS, window, OBJID_CLIENT, current.focus);
}

bool clox_access_pump(void) { return false; }

void clox_access_stop(void) {
    if (window) RemoveWindowSubclass(window, messages, 1);
    window = NULL;
    clear(&current);
    clear(&pending);
    if (com_initialized) CoUninitialize();
    com_initialized = false;
}
