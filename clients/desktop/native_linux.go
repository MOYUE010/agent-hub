package main

import (
	"errors"
	"fmt"
	"github.com/ebitengine/purego"
	"os"
	"runtime"
	"strings"
	"unsafe"
)

type gtkUI struct {
	win, root, clicked uintptr
	widgets            map[string]uintptr
	actions            map[uintptr]string
	queue              chan func()
	active             bool
}

var lib uintptr

func sym[T any](name string) T { var fn T; purego.RegisterLibFunc(&fn, lib, name); return fn }

type ptr = uintptr

func gt(name string) func(ptr, string) { return sym[func(ptr, string)]("gtk_" + name) }
func gi(name string) func(ptr, int)    { return sym[func(ptr, int)]("gtk_" + name) }
func gw(name string) func(ptr)         { return sym[func(ptr)]("gtk_" + name) }
func (g *gtkUI) signal(w ptr, name string, callback ptr) {
	sym[func(ptr, string, ptr, ptr, ptr, int) uint64]("g_signal_connect_data")(w, name, callback, 0, 0, 0)
}
func (g *gtkUI) deferUI(fn func()) { g.queue <- fn }
func (g *gtkUI) get(id string) string {
	w := g.widgets[id]
	if w == 0 {
		return ""
	}
	switch id {
	case "rooms", "saved", "task", "person", "host", "candidate":
		return fmt.Sprint(sym[func(ptr) int32]("gtk_combo_box_get_active")(w))
	}
	return sym[func(ptr) string]("gtk_entry_get_text")(w)
}
func (g *gtkUI) set(id, s string) {
	w := g.widgets[id]
	if w == 0 {
		return
	}
	switch id {
	case "body":
		setBuffer(w, s)
	case "autoUpdates", "updates":
		gt("button_set_label")(w, s)
	case "status":
		gt("label_set_text")(w, clip(s, 75))
		gt("widget_set_tooltip_text")(w, s)
	default:
		gt("entry_set_text")(w, s)
	}
}
func setBuffer(w ptr, s string) {
	buf := sym[func(ptr) ptr]("gtk_text_view_get_buffer")(w)
	sym[func(ptr, string, int)]("gtk_text_buffer_set_text")(buf, s, -1)
}
func (g *gtkUI) copyText(s string) {
	atom := sym[func(string, int) ptr]("gdk_atom_intern")("CLIPBOARD", 0)
	cb := sym[func(ptr) ptr]("gtk_clipboard_get")(atom)
	sym[func(ptr, string, int)]("gtk_clipboard_set_text")(cb, s, -1)
	gw("clipboard_store")(cb)
}
func (g *gtkUI) choose() string {
	g.active = true
	defer func() { g.active = false }()
	w := sym[func(string, ptr, int, string, string) ptr]("gtk_file_chooser_native_new")("选择 Agent Hub 身份文件", g.win, 0, "打开", "取消")
	defer sym[func(ptr)]("g_object_unref")(w)
	filter := sym[func() ptr]("gtk_file_filter_new")()
	gt("file_filter_add_pattern")(filter, "*.key")
	gt("file_filter_set_name")(filter, "身份文件 (*.key)")
	sym[func(ptr, ptr)]("gtk_file_chooser_add_filter")(w, filter)
	if sym[func(ptr) int32]("gtk_native_dialog_run")(w) != -3 {
		return ""
	}
	name := sym[func(ptr) unsafe.Pointer]("gtk_file_chooser_get_filename")(w)
	if name == nil {
		return ""
	}
	defer sym[func(unsafe.Pointer)]("g_free")(name)
	// Copy the filename before releasing GTK's allocation.
	length := sym[func(unsafe.Pointer) uintptr]("strlen")(name)
	return string(unsafe.Slice((*byte)(name), length))
}
func (g *gtkUI) confirm(s string) bool {
	g.active = true
	defer func() { g.active = false }()
	w := sym[func(ptr, int, int, int, string, string) ptr]("gtk_message_dialog_new")(g.win, 1, 2, 4, "%s", s)
	defer gw("widget_destroy")(w)
	return sym[func(ptr) int32]("gtk_dialog_run")(w) == -8
}
func (g *gtkUI) widget(n node) ptr {
	var w ptr
	switch n.kind {
	case "row", "col", "card":
		dir := 1
		if n.kind == "row" {
			dir = 0
		}
		w = sym[func(int, int) ptr]("gtk_box_new")(dir, 11)
		for _, x := range n.children {
			c := g.widget(x)
			expand := 0
			if x.expand {
				expand = 1
			}
			sym[func(ptr, ptr, int, int, int)]("gtk_box_pack_start")(w, c, expand, 1, 0)
		}
	case "button", "primary":
		w = sym[func(string) ptr]("gtk_button_new_with_label")(n.text)
		g.actions[w] = n.id
		g.signal(w, "clicked", g.clicked)
	case "entry", "password":
		w = sym[func() ptr]("gtk_entry_new")()
		if n.kind == "password" {
			gi("entry_set_visibility")(w, 0)
		}
		gt("entry_set_placeholder_text")(w, n.text)
	case "choice":
		w = sym[func() ptr]("gtk_combo_box_text_new")()
		for _, s := range n.options {
			gt("combo_box_text_append_text")(w, clip(s, 26))
		}
		gi("combo_box_set_active")(w, n.index)
	case "body":
		w = sym[func(ptr, ptr) ptr]("gtk_scrolled_window_new")(0, 0)
		text := sym[func() ptr]("gtk_text_view_new")()
		gi("text_view_set_editable")(text, 0)
		gi("text_view_set_cursor_visible")(text, 0)
		gi("text_view_set_wrap_mode")(text, 3)
		for _, side := range []string{"top", "left", "right", "bottom"} {
			gi("text_view_set_"+side+"_margin")(text, 16)
		}
		gi("text_view_set_pixels_below_lines")(text, 5)
		setBuffer(text, n.text)
		sym[func(ptr, ptr)]("gtk_container_add")(w, text)
		g.widgets[n.id] = text
		return w
	case "qr":
		tmp, e := os.CreateTemp("", "hub-*.png")
		if e != nil {
			return g.widget(label("无法生成二维码"))
		}
		defer os.Remove(tmp.Name())
		_, _ = tmp.Write(qrImage(n.text))
		tmp.Close()
		w = sym[func(string) ptr]("gtk_image_new_from_file")(tmp.Name())
	default:
		w = sym[func(string) ptr]("gtk_label_new")(n.text)
		gi("widget_set_halign")(w, 1)
		gi("label_set_ellipsize")(w, 3)
		gi("label_set_max_width_chars")(w, 70)
		if n.text != "" {
			gt("widget_set_tooltip_text")(w, n.text)
		}
	}
	gt("widget_set_name")(w, n.kind)
	if n.id != "" {
		g.widgets[n.id] = w
	}
	return w
}
func (g *gtkUI) render(n node) {
	if g.root != 0 {
		gw("widget_destroy")(g.root)
	}
	g.widgets = map[string]ptr{}
	g.actions = map[ptr]string{}
	g.root = g.widget(n)
	sym[func(ptr, ptr)]("gtk_container_add")(g.win, g.root)
	gw("widget_show_all")(g.win)
}
func native(c *client) error {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	var err error
	lib, err = purego.Dlopen("libgtk-3.so.0", purego.RTLD_NOW|purego.RTLD_GLOBAL)
	if err != nil {
		return err
	}
	if sym[func(ptr, ptr) int32]("gtk_init_check")(0, 0) == 0 {
		return errors.New("请在图形桌面中打开 Agent Hub")
	}
	g := &gtkUI{queue: make(chan func(), 16)}
	d := &desk{c: c, ui: g}
	g.win = sym[func(int) ptr]("gtk_window_new")(0)
	gt("window_set_title")(g.win, "Agent Hub · 协作台")
	gt("window_set_icon_name")(g.win, "agent-hub")
	gi("container_set_border_width")(g.win, 20)
	sym[func(ptr, int, int)]("gtk_window_set_default_size")(g.win, 1020, 710)
	gi("window_set_position")(g.win, 1)
	css := sym[func() ptr]("gtk_css_provider_new")()
	sym[func(ptr, string, int, ptr) int32]("gtk_css_provider_load_from_data")(css, strings.TrimSpace(themeCSS), -1, 0)
	sym[func(ptr, ptr, int)]("gtk_style_context_add_provider_for_screen")(sym[func() ptr]("gdk_screen_get_default")(), css, 650)
	g.clicked = purego.NewCallback(func(w, unused ptr) ptr {
		if id := g.actions[w]; id != "" {
			g.deferUI(func() { d.press(id) })
		}
		return 0
	})
	g.signal(g.win, "destroy", purego.NewCallback(func(w, unused ptr) ptr { sym[func()]("gtk_main_quit")(); return 0 }))
	cb := purego.NewCallback(func(_ ptr) int32 {
		if !g.active {
			select {
			case f := <-g.queue:
				f()
			default:
				d.tick()
			}
		}
		return 1
	})
	sym[func(int, ptr, ptr) uint32]("g_timeout_add")(60, cb, 0)
	d.loginPage()
	d.checkAtLaunch()
	sym[func()]("gtk_main")()
	return nil
}

const themeCSS = `
window.background {background:#edf3f2;}
#card {background:#ffffff; border:1px solid #d7e4e2; border-radius:14px;padding:23px;}
#title {font-size:21px;font-weight:bold;color:#103f39;margin-bottom:7px;}
#hint {font-size:13px;color:#526e69;}
#label {font-weight:bold;color:#213e39;}
#entry,#password,button,combobox button {border-radius:8px;min-height:30px;padding:4px 11px;}
#entry,#password {background:white;color:#18372e;border:1px solid #bcd4ce;}
#button,combobox button {background:#f5f9f8;color:#193e35;border:1px solid #d6e2df;box-shadow:none;text-shadow:none;}
#button:hover {background:#d9efe9;}
#primary {background:#087562;color:#fff;border:1px solid #087562;text-shadow:none;box-shadow:none;font-weight:bold;}
#primary:hover {background:#09584c;}
textview, textview text {color:#193d37;background:#f5f9f8;font-size:15px;}
`
