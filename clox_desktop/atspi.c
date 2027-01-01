#include <atk/atk.h>
#include <atk-bridge.h>
#include <gio/gio.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>


// ATK owns the D-Bus protocol. Clox supplies one preorder snapshot per
// presented frame and owns keyboard focus. All calls run on SDL's UI thread.
typedef struct {
    AtkObject parent;
    GPtrArray *children;
    int index;
    bool focused, selected, enabled;
    char *value;
    int length, anchor, caret;
} CloxObject;

typedef AtkObjectClass CloxObjectClass;
typedef CloxObject CloxText;
typedef CloxObjectClass CloxTextClass;
typedef CloxObject CloxFrame;
typedef CloxObjectClass CloxFrameClass;

static void text_interface(AtkTextIface *iface);
G_DEFINE_TYPE(CloxObject, clox_object, ATK_TYPE_OBJECT)
G_DEFINE_TYPE_WITH_CODE(CloxText, clox_text, clox_object_get_type(),
                        G_IMPLEMENT_INTERFACE(ATK_TYPE_TEXT, text_interface))
G_DEFINE_TYPE_WITH_CODE(CloxFrame, clox_frame, clox_object_get_type(),
                        G_IMPLEMENT_INTERFACE(ATK_TYPE_WINDOW, NULL))

static GPtrArray *objects;
static guint next_id;
static bool checked, registered, active;
static CloxObject *focused;

static int child_count(AtkObject *object) {
    return ((CloxObject *)object)->children->len;
}

static AtkObject *ref_child(AtkObject *object, int index) {
    if (index < 0 || index >= child_count(object)) return NULL;
    return g_object_ref(g_ptr_array_index(((CloxObject *)object)->children, index));
}

static int index_in_parent(AtkObject *object) {
    return ((CloxObject *)object)->index;
}

static bool toggle(AtkRole role) {
    return role == ATK_ROLE_CHECK_BOX || role == ATK_ROLE_RADIO_BUTTON;
}

static AtkStateSet *states(AtkObject *object) {
    CloxObject *node = (CloxObject *)object;
    AtkRole role = atk_object_get_role(object);
    AtkStateSet *set = atk_state_set_new();
    atk_state_set_add_state(set, ATK_STATE_VISIBLE);
    atk_state_set_add_state(set, ATK_STATE_SHOWING);
    if (node->enabled) {
        atk_state_set_add_state(set, ATK_STATE_ENABLED);
        atk_state_set_add_state(set, ATK_STATE_SENSITIVE);
        if (role == ATK_ROLE_ENTRY || role == ATK_ROLE_PASSWORD_TEXT || role == ATK_ROLE_PAGE_TAB ||
            role == ATK_ROLE_PUSH_BUTTON || role == ATK_ROLE_LINK ||
            role == ATK_ROLE_DOCUMENT_WEB || role == ATK_ROLE_TEXT ||
            role == ATK_ROLE_COMBO_BOX || toggle(role)) {
            atk_state_set_add_state(set, ATK_STATE_FOCUSABLE);
        }
    }
    if (active && role == ATK_ROLE_FRAME) atk_state_set_add_state(set, ATK_STATE_ACTIVE);
    if (active && node->focused) atk_state_set_add_state(set, ATK_STATE_FOCUSED);
    if (role == ATK_ROLE_PAGE_TAB) atk_state_set_add_state(set, ATK_STATE_SELECTABLE);
    if (toggle(role)) atk_state_set_add_state(set, ATK_STATE_CHECKABLE);
    if (node->selected) atk_state_set_add_state(set, toggle(role) ? ATK_STATE_CHECKED : ATK_STATE_SELECTED);
    if (role == ATK_ROLE_ENTRY || role == ATK_ROLE_PASSWORD_TEXT || role == ATK_ROLE_TEXT) {
        atk_state_set_add_state(set, ATK_STATE_EDITABLE);
        atk_state_set_add_state(set, role == ATK_ROLE_TEXT ? ATK_STATE_MULTI_LINE : ATK_STATE_SINGLE_LINE);
    }
    if (role == ATK_ROLE_DOCUMENT_WEB) {
        atk_state_set_add_state(set, ATK_STATE_MULTI_LINE);
        atk_state_set_add_state(set, ATK_STATE_READ_ONLY);
    }
    if (ATK_IS_TEXT(object) && role != ATK_ROLE_COMBO_BOX)
        atk_state_set_add_state(set, ATK_STATE_SELECTABLE_TEXT);
    return set;
}

static void finalize(GObject *object) {
    CloxObject *node = (CloxObject *)object;
    g_ptr_array_free(node->children, TRUE);
    g_free(node->value);
    G_OBJECT_CLASS(clox_object_parent_class)->finalize(object);
}

static void clox_object_class_init(CloxObjectClass *klass) {
    G_OBJECT_CLASS(klass)->finalize = finalize;
    klass->get_n_children = child_count;
    klass->ref_child = ref_child;
    klass->get_index_in_parent = index_in_parent;
    klass->ref_state_set = states;
}

static void clox_object_init(CloxObject *node) {
    node->children = g_ptr_array_new();
    node->index = -1;
}

static void clox_frame_init(CloxFrame *node) { (void)node; }
static void clox_frame_class_init(CloxFrameClass *klass) { (void)klass; }
static void clox_text_init(CloxText *node) { node->value = g_strdup(""); }
static void clox_text_class_init(CloxTextClass *klass) { (void)klass; }

static char *read_text(AtkText *text, int start, int end) {
    CloxObject *node = (CloxObject *)text;
    start = CLAMP(start, 0, node->length);
    end = end < 0 ? node->length : CLAMP(end, start, node->length);
    return g_utf8_substring(node->value, start, end);
}

static gunichar character(AtkText *text, int at) {
    CloxObject *node = (CloxObject *)text;
    if (at < 0 || at >= node->length) return 0;
    return g_utf8_get_char(g_utf8_offset_to_pointer(node->value, at));
}

static char *at_offset(AtkText *text, int offset, AtkTextGranularity unit,
                       int *start, int *end) {
    CloxObject *node = (CloxObject *)text;
    *start = *end = CLAMP(offset, 0, node->length);
    if (*start == node->length) return g_strdup("");
    const char *pos = g_utf8_offset_to_pointer(node->value, *start);
    const char *left = pos, *right = g_utf8_next_char(pos);
    if (unit != ATK_TEXT_GRANULARITY_CHAR) {
        bool word = unit == ATK_TEXT_GRANULARITY_WORD;
        while (left > node->value) {
            const char *before = g_utf8_prev_char(left);
            if (*before == '\n' || (word && g_unichar_isspace(g_utf8_get_char(before)))) break;
            left = before;
        }
        if (*pos != '\n') {
            while (*right && *right != '\n' && !(word && g_unichar_isspace(g_utf8_get_char(right))))
                right = g_utf8_next_char(right);
        }
    }
    *start = g_utf8_pointer_to_offset(node->value, left);
    *end = *start + g_utf8_pointer_to_offset(left, right);
    return g_strndup(left, right - left);
}

static int count(AtkText *text) { return ((CloxObject *)text)->length; }
static int caret(AtkText *text) { return ((CloxObject *)text)->caret; }
static int selections(AtkText *text) { return caret(text) != ((CloxObject *)text)->anchor; }

static char *selection(AtkText *text, int index, int *start, int *end) {
    CloxObject *node = (CloxObject *)text;
    if (index || !selections(text)) return NULL;
    *start = MIN(node->anchor, node->caret);
    *end = MAX(node->anchor, node->caret);
    return read_text(text, *start, *end);
}

static void text_interface(AtkTextIface *iface) {
    iface->get_text = read_text;
    iface->get_character_count = count;
    iface->get_character_at_offset = character;
    iface->get_string_at_offset = at_offset;
    iface->get_caret_offset = caret;
    iface->get_n_selections = selections;
    iface->get_selection = selection;
}

static void update_text(CloxObject *node, const char *bytes, size_t size,
                        uint32_t anchor, uint32_t caret_offset) {
    bool changed = strlen(node->value) != size || (size && memcmp(node->value, bytes, size));
    if (changed) {
        if (registered && node->length)
            g_signal_emit_by_name(node, "text-changed::delete", 0, node->length);
        g_free(node->value);
        node->value = g_utf8_make_valid(bytes, size);
        node->length = g_utf8_strlen(node->value, -1);
        if (registered && node->length)
            g_signal_emit_by_name(node, "text-changed::insert", 0, node->length);
    }
    int old_caret = node->caret;
    int old_anchor = node->anchor;
    node->anchor = g_utf8_strlen(node->value, MIN(anchor, size));
    node->caret = g_utf8_strlen(node->value, MIN(caret_offset, size));
    if (registered && old_caret != node->caret)
        g_signal_emit_by_name(node, "text-caret-moved", node->caret);
    if (registered && (old_anchor != node->anchor || old_caret != node->caret) &&
        (old_anchor != old_caret || node->anchor != node->caret))
        g_signal_emit_by_name(node, "text-selection-changed");
}

static AtkObject *root(void) { return g_ptr_array_index(objects, 0); }
static const char *toolkit(void) { return "Clox"; }
static const char *version(void) { return "0.1"; }

static bool requested(void) {
    const char *override = g_getenv("CLOX_ACCESSIBILITY");
    if (override) return strcmp(override, "0") != 0;
    if (g_getenv("AT_SPI_BUS_ADDRESS")) return true;
    if (!g_getenv("DBUS_SESSION_BUS_ADDRESS")) return false;
    GDBusConnection *session = g_bus_get_sync(G_BUS_TYPE_SESSION, NULL, NULL);
    if (!session) return false;
    GVariant *response = g_dbus_connection_call_sync(
        session, "org.a11y.Bus", "/org/a11y/bus", "org.freedesktop.DBus.Properties",
        "Get", g_variant_new("(ss)", "org.a11y.Status", "IsEnabled"), G_VARIANT_TYPE("(v)"),
        G_DBUS_CALL_FLAGS_NO_AUTO_START, 75, NULL, NULL);
    g_object_unref(session);
    if (!response) return false;
    GVariant *enabled;
    g_variant_get(response, "(v)", &enabled);
    bool on = g_variant_is_of_type(enabled, G_VARIANT_TYPE_BOOLEAN) && g_variant_get_boolean(enabled);
    g_variant_unref(enabled);
    g_variant_unref(response);
    return on;
}

bool clox_access_begin(void) {
    if (!checked) {
        checked = true;
        if (requested()) objects = g_ptr_array_new_with_free_func(g_object_unref);
    }
    next_id = 0;
    return objects != NULL;
}

static void truncate_tree(guint keep) {
    while (objects->len > keep) {
        CloxObject *node = g_ptr_array_index(objects, objects->len - 1);
        CloxObject *parent = (CloxObject *)atk_object_get_parent(ATK_OBJECT(node));
        if (focused == node) focused = NULL;
        if (parent) {
            g_ptr_array_remove_index(parent->children, node->index);
            if (registered)
                g_signal_emit_by_name(parent, "children-changed::remove", node->index, node);
            atk_object_set_parent(ATK_OBJECT(node), NULL);
        }
        g_ptr_array_remove_index(objects, objects->len - 1);
    }
}

void clox_access_node(uint32_t parent_id, uint32_t role_id,
                      const char *name, size_t name_len, const char *value, size_t value_len,
                      bool focus, bool selected, bool enabled, uint32_t anchor, uint32_t offset) {
    // Same ordinal order as Blood's AccessRole.
    static const AtkRole roles[] = {
        ATK_ROLE_APPLICATION, ATK_ROLE_FRAME, ATK_ROLE_PAGE_TAB_LIST, ATK_ROLE_PAGE_TAB,
        ATK_ROLE_TOOL_BAR, ATK_ROLE_PUSH_BUTTON, ATK_ROLE_ENTRY, ATK_ROLE_DOCUMENT_WEB,
        ATK_ROLE_LINK, ATK_ROLE_HEADING, ATK_ROLE_STATIC, ATK_ROLE_STATUSBAR,
        ATK_ROLE_CHECK_BOX, ATK_ROLE_RADIO_BUTTON, ATK_ROLE_COMBO_BOX, ATK_ROLE_TEXT,
        ATK_ROLE_PASSWORD_TEXT
    };
    AtkRole role = roles[role_id];
    CloxObject *parent = next_id ? g_ptr_array_index(objects, parent_id) : NULL;
    if (next_id < objects->len) {
        AtkObject *previous = g_ptr_array_index(objects, next_id);
        if (atk_object_get_role(previous) != role ||
            atk_object_get_parent(previous) != (AtkObject *)parent) truncate_tree(next_id);
    }
    bool added = next_id == objects->len;
    if (added) {
        GType type = clox_object_get_type();
        if (role == ATK_ROLE_FRAME) type = clox_frame_get_type();
        if (role == ATK_ROLE_ENTRY || role == ATK_ROLE_PASSWORD_TEXT || role == ATK_ROLE_DOCUMENT_WEB ||
            role == ATK_ROLE_COMBO_BOX || role == ATK_ROLE_TEXT) type = clox_text_get_type();
        CloxObject *node = g_object_new(type, NULL);
        atk_object_set_role(ATK_OBJECT(node), role);
        if (parent) {
            node->index = parent->children->len;
            g_ptr_array_add(parent->children, node);
            atk_object_set_parent(ATK_OBJECT(node), ATK_OBJECT(parent));
        }
        g_ptr_array_add(objects, node);
    }
    CloxObject *node = g_ptr_array_index(objects, next_id++);
    AtkObject *object = ATK_OBJECT(node);
    const char *old_name = atk_object_get_name(object);
    if (!old_name || strlen(old_name) != name_len || (name_len && memcmp(old_name, name, name_len))) {
        char *copy = g_utf8_make_valid(name_len ? name : "", name_len);
        atk_object_set_name(object, copy);
        g_free(copy);
    }
    if (ATK_IS_TEXT(object)) update_text(node, value_len ? value : "", value_len, anchor, offset);
    if (node->enabled != enabled) {
        node->enabled = enabled;
        if (registered) {
            atk_object_notify_state_change(object, ATK_STATE_ENABLED, enabled);
            atk_object_notify_state_change(object, ATK_STATE_SENSITIVE, enabled);
        }
    }
    if (node->selected != selected) {
        node->selected = selected;
        if (registered)
            atk_object_notify_state_change(object, toggle(role) ? ATK_STATE_CHECKED : ATK_STATE_SELECTED, selected);
    }
    if (registered && added && parent)
        g_signal_emit_by_name(parent, "children-changed::add", node->index, node);
    if (node->focused != focus) {
        node->focused = focus;
        if (focus) focused = node;
        else if (focused == node) focused = NULL;
        if (registered && active) atk_object_notify_state_change(object, ATK_STATE_FOCUSED, focus);
    }
}

void clox_access_active(bool gained) {
    if (!registered || active == gained) return;
    active = gained;
    AtkObject *frame = g_ptr_array_index(objects, 1);
    atk_object_notify_state_change(frame, ATK_STATE_ACTIVE, active);
    g_signal_emit_by_name(frame, active ? "activate" : "deactivate");
    if (focused) atk_object_notify_state_change(ATK_OBJECT(focused), ATK_STATE_FOCUSED, active);
}

void clox_access_stop(void) {
    if (!objects) return;
    if (registered) {
        clox_access_active(false);
        atk_bridge_adaptor_cleanup();
        registered = false;
    }
    truncate_tree(0);
    g_clear_pointer(&objects, g_ptr_array_unref);
}

void clox_access_end(void) {
    truncate_tree(next_id);
    if (registered) return;
    AtkUtilClass *util = g_type_class_ref(ATK_TYPE_UTIL);
    util->get_root = root;
    util->get_toolkit_name = toolkit;
    util->get_toolkit_version = version;
    if (atk_bridge_adaptor_init(NULL, NULL) != 0) {
        clox_access_stop();
        return;
    }
    registered = true;
    g_signal_emit_by_name(g_ptr_array_index(objects, 1), "create");
    clox_access_active(true);
}

bool clox_access_pump(void) {
    if (!registered) return false;
    for (int i = 0; i < 32 && g_main_context_iteration(NULL, FALSE); i++) {}
    return true;
}
