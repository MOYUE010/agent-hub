package main

import (
	"bytes"
	"fmt"
	"image/png"
	"runtime"
	"strings"
	"time"

	"github.com/lxn/walk"
	w "github.com/lxn/walk/declarative"
)

type windowsUI struct {
	bind    []func()
	win     *walk.MainWindow
	root    *walk.Composite
	buttons map[string]*walk.PushButton
	labels  map[string]*walk.Label
	edits   map[string]*walk.LineEdit
	choices map[string]*walk.ComboBox
	body    *walk.TextEdit
	image   *walk.Bitmap
	desk    *desk
}

func (ui *windowsUI) deferUI(fn func()) { ui.win.Synchronize(fn) }
func (ui *windowsUI) confirm(s string) bool {
	return walk.MsgBox(ui.win, "Agent Hub", s, walk.MsgBoxYesNo|walk.MsgBoxIconQuestion|walk.MsgBoxDefButton2) == walk.DlgCmdYes
}
func (ui *windowsUI) choose() string {
	dlg := walk.FileDialog{Title: "选择身份密钥", Filter: "Agent Hub (*.key)|*.key"}
	if ok, err := dlg.ShowOpen(ui.win); err == nil && ok {
		return dlg.FilePath
	}
	return ""
}
func (ui *windowsUI) copyText(s string) { _ = walk.Clipboard().SetText(s) }
func (ui *windowsUI) get(id string) string {
	if x := ui.edits[id]; x != nil {
		return x.Text()
	}
	if x := ui.choices[id]; x != nil {
		return fmt.Sprint(x.CurrentIndex())
	}
	return ""
}
func winText(s string) string {
	return strings.ReplaceAll(strings.ReplaceAll(s, "\r\n", "\n"), "\n", "\r\n")
}
func (ui *windowsUI) set(id, s string) {
	if id == "body" && ui.body != nil {
		if ui.body.Text() != winText(s) {
			ui.body.SetText(winText(s))
		}
		return
	}
	if x := ui.edits[id]; x != nil {
		x.SetText(s)
	}
	if b := ui.buttons[id]; b != nil {
		b.SetText(s)
	}
	if x := ui.labels[id]; x != nil {
		x.SetText(clip(s, 78))
		x.SetToolTipText(s)
	}
}
func (ui *windowsUI) widget(n node) w.Widget {
	stretch := 1
	if n.expand {
		stretch = 5
	}
	ft := w.Font{Family: "Microsoft YaHei UI", PointSize: 10}
	switch n.kind {
	case "row", "col", "card":
		var items []w.Widget
		for _, x := range n.children {
			items = append(items, ui.widget(x))
		}
		var layout w.Layout = w.VBox{MarginsZero: true, Spacing: 9}
		if n.kind == "row" {
			layout = w.HBox{MarginsZero: true, Spacing: 12}
		}
		if n.kind == "card" {
			layout = w.VBox{Margins: w.Margins{Left: 18, Top: 18, Right: 18, Bottom: 18}, Spacing: 10}
		}
		v := w.Composite{Children: items, Layout: layout, StretchFactor: stretch}
		if n.kind == "card" {
			v.Background = w.SolidColorBrush{Color: walk.RGB(255, 255, 255)}
		}
		return v
	case "button", "primary":
		ft.Bold = n.kind == "primary"
		x := new(*walk.PushButton)
		ui.bind = append(ui.bind, func() { ui.buttons[n.id] = *x })
		return w.PushButton{AssignTo: x, Text: n.text, Font: ft, MinSize: w.Size{Width: 110, Height: 34}, StretchFactor: stretch, OnClicked: func() { ui.deferUI(func() { ui.desk.press(n.id) }) }}
	case "entry", "password":
		x := new(*walk.LineEdit)
		ui.pendingEdit(n.id, x)
		return w.LineEdit{AssignTo: x, PasswordMode: n.kind == "password", CueBanner: n.text, MinSize: w.Size{Width: 160, Height: 32}, StretchFactor: stretch}
	case "choice":
		x := new(*walk.ComboBox)
		ui.pendingChoice(n.id, x)
		return w.ComboBox{AssignTo: x, Model: n.options, CurrentIndex: n.index, MinSize: w.Size{Width: 166, Height: 28}, StretchFactor: stretch}
	case "body":
		return w.TextEdit{AssignTo: &ui.body, Text: winText(n.text), ReadOnly: true, VScroll: true, StretchFactor: 10, MinSize: w.Size{Height: 132}, TextColor: walk.RGB(21, 56, 53)}
	case "qr":
		img, e := png.Decode(bytes.NewReader(qrImage(n.text)))
		if e == nil {
			ui.image, e = walk.NewBitmapFromImage(img)
		}
		if e != nil {
			return w.Label{Text: "无法生成二维码"}
		}
		return w.ImageView{Image: ui.image, Mode: w.ImageViewModeCenter, MinSize: w.Size{Height: 222}}
	default:
		if n.kind == "title" {
			ft.Bold = true
			ft.PointSize = 16
		}
		color := walk.RGB(19, 64, 54)
		if n.kind == "hint" {
			color = walk.RGB(81, 112, 105)
			ft.PointSize = 9
		}
		x := new(*walk.Label)
		if n.id != "" {
			ui.bind = append(ui.bind, func() { ui.labels[n.id] = *x })
		}
		return w.Label{AssignTo: x, Text: strings.ReplaceAll(n.text, "&", "&&"), TextColor: color, Font: ft, StretchFactor: stretch}
	}
}
func (ui *windowsUI) pendingEdit(id string, x **walk.LineEdit) {
	ui.bind = append(ui.bind, func() { ui.edits[id] = *x })
}
func (ui *windowsUI) pendingChoice(id string, x **walk.ComboBox) {
	ui.bind = append(ui.bind, func() { ui.choices[id] = *x })
}
func (ui *windowsUI) render(n node) {
	ui.win.SetSuspended(true)
	defer ui.win.SetSuspended(false)
	if ui.root != nil {
		ui.root.Dispose()
		ui.root = nil
	}
	if ui.image != nil {
		ui.image.Dispose()
		ui.image = nil
	}
	ui.bind = nil
	ui.body = nil
	ui.edits = map[string]*walk.LineEdit{}
	ui.choices = map[string]*walk.ComboBox{}
	ui.buttons = map[string]*walk.PushButton{}
	ui.labels = map[string]*walk.Label{}
	tree := ui.widget(n).(w.Composite)
	tree.AssignTo = &ui.root
	if err := tree.Create(w.NewBuilder(ui.win)); err != nil {
		walk.MsgBox(ui.win, "无法显示界面", err.Error(), walk.MsgBoxIconError)
		return
	}
	for _, fn := range ui.bind {
		fn()
	}
	ui.root.SetVisible(true)
}
func native(c *client) error {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	ui := &windowsUI{}
	d := &desk{c: c, ui: ui}
	ui.desk = d
	win := w.MainWindow{AssignTo: &ui.win, Title: "Agent Hub · 协作台", Size: w.Size{Width: 1060, Height: 756}, MinSize: w.Size{Width: 870, Height: 620}, Font: w.Font{Family: "Microsoft YaHei UI", PointSize: 10}, Background: w.SolidColorBrush{Color: walk.RGB(237, 243, 242)}, Layout: w.VBox{}}
	if e := win.Create(); e != nil {
		return e
	}
	d.loginPage()
	d.checkAtLaunch()
	ui.win.Show()
	stop := make(chan struct{})
	defer close(stop)
	go func() {
		t := time.NewTicker(time.Second)
		defer t.Stop()
		for {
			select {
			case <-t.C:
				ui.deferUI(d.tick)
			case <-stop:
				return
			}
		}
	}()
	ui.win.Run()
	return nil
}
