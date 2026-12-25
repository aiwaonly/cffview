"""Tkinter GUI for browsing cffview case settings."""

import re
import sys
import json
import tkinter as tk
from typing import Any
from tkinter import ttk
from tkinter import font as tkfont
from collections.abc import Callable

import sv_ttk
import darkdetect

_THEMES = {
    'dark': {
        'window': '#1c1c1c',
        'panel': '#1c1c1c',
        'menu_bg': '#252526',
        'menu_active_bg': '#57c8ff',
        'menu_active_fg': '#1c1c1c',
        'fg': '#fafafa',
        'muted': '#a8a8a8',
        'select_bg': '#2f60d8',
        'select_fg': '#ffffff',
        'left_border': '#ff7eb6',
        'right_border': '#ffb454',
        'levels': ('#61d6ff', '#66d96e', '#e5e56b', '#e784e0', '#86a8ff', '#ff7b72'),
        'string': '#ffffff',
        'primitive': '#c8c8c8',
        'bracket': '#7a7a7a',
    },
    'light': {
        'window': '#fafafa',
        'panel': '#fafafa',
        'menu_bg': '#ffffff',
        'menu_active_bg': '#005fb8',
        'menu_active_fg': '#ffffff',
        'fg': '#1c1c1c',
        'muted': '#666666',
        'select_bg': '#cfe6ff',
        'select_fg': '#102a43',
        'left_border': '#00796b',
        'right_border': '#c2410c',
        'levels': ('#0b6bcb', '#1a7f37', '#8a6d00', '#a13d9b', '#3b5bdb', '#c0392b'),
        'string': '#1c1c1c',
        'primitive': '#3a3a3a',
        'bracket': '#888888',
    },
}

_GROUPED_KEYS = ('materials', 'boundary')
_DIRECT_DICT_KEYS = (
    'solution', 'report-definitions', 'plotsets', 'monitorsets', 'surfaces', 'mesh',
    'contours', 'vectors', 'pathlines', 'xy-plot', 'scene', 'parameters',
)
_JSON_KEY_RE = re.compile(r'^("(?:[^"\\]|\\.)*")(:\s*)(.+)$')


def _system_theme() -> str:
    """Return the system app theme."""
    return 'dark' if darkdetect.isDark() else 'light'


def _enable_dpi_awareness() -> None:
    if sys.platform != 'win32':
        return
    import ctypes
    try:
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except (AttributeError, OSError):
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


class CFFViewGUI(tk.Tk):
    """Tkinter window showing the parsed settings as a tree."""

    def __init__(self, data: dict[str, Any], file_name: str) -> None:
        _enable_dpi_awareness()
        initial_theme = _system_theme()
        initial_dark = initial_theme == 'dark'
        super().__init__()

        self.withdraw()
        if sys.platform == 'win32':
            self.attributes('-alpha', 0.0)

        self.title(f'cffview - {file_name}')
        self.configure(bg=_THEMES[initial_theme]['window'])

        self._scale = self.winfo_fpixels('1i') / 96.0
        self.geometry(f'{int(1200 * self._scale)}x{int(760 * self._scale)}')
        self.minsize(int(720 * self._scale), int(420 * self._scale))

        self._values: dict[str, Any] = {}
        self._paths: dict[str, str] = {}
        self._labels: dict[str, str] = {}
        self._depths: dict[str, int] = {}
        self._next_id = 0
        self._system_theme = initial_theme
        self._dark = initial_dark

        self._style = ttk.Style(self)
        sv_ttk.set_theme('dark' if self._dark else 'light', self)
        self.bind_class('Tk', '<<ThemeChanged>>', self._on_theme_changed, add='+')
        self._configure_fonts()

        self._build_ui(file_name)
        self._populate_tree(data)
        self._bind_events()
        self._apply_theme()
        self.bind('<Map>', self._on_map, add='+')
        self.after(1000, self._poll_system_theme)
        self.after_idle(self._show_window)

    def _configure_fonts(self) -> None:
        for name, size in {
            'TkDefaultFont': 10,
            'TkTextFont': 10,
            'TkHeadingFont': 10,
            'TkMenuFont': 10,
            'TkIconFont': 10,
            'TkTooltipFont': 10,
            'SunValleyCaptionFont': 11,
            'SunValleyBodyFont': 12,
            'SunValleyBodyStrongFont': 12,
            'SunValleyBodyLargeFont': 15,
            'SunValleySubtitleFont': 18,
            'SunValleyTitleFont': 23,
        }.items():
            try:
                tkfont.nametofont(name).configure(size=size)
            except tk.TclError:
                pass

        families = set(tkfont.families(self))
        family = next(
            (name for name in ('Cascadia Mono', 'Consolas', 'DejaVu Sans Mono', 'Courier New')
             if name in families),
            tkfont.nametofont('TkFixedFont').actual('family'),
        )
        self._detail_font = tkfont.Font(root=self, family=family, size=12)
        body_font = tkfont.nametofont('SunValleyBodyFont')
        space_width = max(1, body_font.measure(' '))
        self._leaf_prefix = ' ' * max(1, round(body_font.measure('▸ ') / space_width))

    def _build_ui(self, file_name: str) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        margin = round(20 * self._scale)
        top_margin = round(5 * self._scale)
        main = ttk.Frame(self, padding=(margin, top_margin, margin, margin))
        main.grid(row=0, column=0, sticky='nsew')
        main.columnconfigure(0, weight=2, uniform='pane')
        main.columnconfigure(1, weight=3, uniform='pane')
        main.rowconfigure(0, weight=1)

        tree_panel = ttk.LabelFrame(
            main, text=file_name, padding=(8, 4, 8, 8), style='CffLeft.TLabelframe'
        )
        tree_panel.grid(row=0, column=0, sticky='nsew', padx=(0, round(10 * self._scale)))
        tree_panel.rowconfigure(0, weight=1)
        tree_panel.columnconfigure(0, weight=1)
        self.tree_title = ttk.Label(
            tree_panel, text=file_name, padding=(12, 2), font='SunValleyCaptionFont'
        )
        tree_panel.configure(labelwidget=self.tree_title)

        self.tree = ttk.Treeview(
            tree_panel,
            show='tree',
            selectmode='browse',
        )
        self.tree.grid(row=0, column=0, sticky='nsew')
        self.tree_scrollbar = ttk.Scrollbar(tree_panel, orient='vertical', command=self.tree.yview)
        self.tree_scrollbar.grid(row=0, column=1, sticky='ns')
        self.tree_scrollbar.grid_remove()
        self.tree.configure(yscrollcommand=self._scrollbar_callback(self.tree_scrollbar))

        self.detail_panel = ttk.LabelFrame(
            main,
            text='Details',
            padding=(10, 6, 10, 10),
            style='CffRight.TLabelframe',
        )
        self.detail_panel.grid(row=0, column=1, sticky='nsew')
        self.detail_panel.rowconfigure(0, weight=1)
        self.detail_panel.columnconfigure(0, weight=1)
        self.detail_title = ttk.Label(
            self.detail_panel, text='Details', padding=(12, 2), font='SunValleyCaptionFont'
        )
        self.detail_panel.configure(labelwidget=self.detail_title)

        self.detail = tk.Text(
            self.detail_panel,
            wrap='none',
            state='disabled',
            borderwidth=0,
            highlightthickness=0,
            padx=10,
            pady=8,
            font=self._detail_font,
            relief='flat',
        )
        self.detail.grid(row=0, column=0, sticky='nsew')
        self.detail_scrollbar = ttk.Scrollbar(
            self.detail_panel, orient='vertical', command=self.detail.yview
        )
        self.detail_scrollbar.grid(row=0, column=1, sticky='ns')
        self.detail_scrollbar.grid_remove()
        self.detail_xscrollbar = ttk.Scrollbar(
            self.detail_panel, orient='horizontal', command=self.detail.xview
        )
        self.detail_xscrollbar.grid(row=1, column=0, sticky='ew')
        self.detail_xscrollbar.grid_remove()
        self.detail.configure(
            yscrollcommand=self._scrollbar_callback(self.detail_scrollbar),
            xscrollcommand=self._scrollbar_callback(self.detail_xscrollbar),
        )

        self.detail.configure(state='normal')
        self.detail.insert('end', 'Select a leaf node to view details.', 'primitive')
        self.detail.configure(state='disabled')

        self.detail_menu = tk.Menu(self.detail, tearoff=0)
        self.detail_menu.add_command(label='  Copy  ', command=self._copy_detail_selection)

    def _insert_node(self, parent: str, label: str, value: Any) -> str:
        self._next_id += 1
        iid = f'node{self._next_id}'
        parent_path = self._paths.get(parent, '')
        path = f'{parent_path} > {label}' if parent_path else label
        self.tree.insert(parent, 'end', iid=iid, text=label, open=False)
        self._labels[iid] = label
        self._depths[iid] = self._depths.get(parent, -1) + 1
        self.tree.item(iid, tags=(f'tree_level{self._depths[iid] % 6}',))
        self._values[iid] = value
        self._paths[iid] = path
        return iid

    def _populate_tree(self, data: dict[str, Any]) -> None:
        for key, value in data.items():
            if key in _GROUPED_KEYS:
                node = self._insert_node('', key, value)
                for type_name, entries in value.items():
                    type_node = self._insert_node(node, str(type_name), None)
                    for name, entry in entries.items():
                        self._insert_node(type_node, str(name), entry)
            elif key in _DIRECT_DICT_KEYS:
                node = self._insert_node('', key, value)
                for name, entry in value.items():
                    self._insert_node(node, str(name), entry)
            else:
                self._insert_node('', key, value)
        self._refresh_tree_texts()

    def _refresh_tree_texts(self) -> None:
        for iid, label in self._labels.items():
            if self.tree.get_children(iid):
                marker = '▾' if self.tree.item(iid, 'open') else '▸'
                text = f'{marker} {label}'
            else:
                text = f'{self._leaf_prefix}{label}'
            if self.tree.item(iid, 'text') != text:
                self.tree.item(iid, text=text)

    def _bind_events(self) -> None:
        self.tree.bind('<<TreeviewSelect>>', self._on_select)
        self.tree.bind('<<TreeviewOpen>>', lambda event: self._refresh_tree_texts())
        self.tree.bind('<<TreeviewClose>>', lambda event: self._refresh_tree_texts())
        self.tree.bind('<Button-1>', self._on_click)
        self.tree.bind('<Return>', self._on_enter)
        self.tree.bind('<space>', self._on_space)
        self.tree.bind('<Shift-Left>', self._on_parent)
        self.tree.bind('<Shift-Right>', self._on_parent_next_sibling)
        self.tree.bind('<Shift-Up>', self._on_prev_sibling)
        self.tree.bind('<Shift-Down>', self._on_next_sibling)
        self.tree.bind('<Shift-space>', self._on_toggle_siblings)
        self._bind_scroll(self.tree, 1)
        self._bind_scroll(self.detail, 3)
        self.detail.bind('<Button-3>', self._on_detail_context_menu)

        for widget in (self, self.tree, self.detail):
            widget.bind('<KeyPress-d>', self._on_toggle_theme)
            widget.bind('<KeyPress-q>', self._on_quit)

    def _on_select(self, _event: Any = None) -> None:
        selection = self.tree.selection()
        if selection:
            self._show_leaf(selection[0])

    def _show_leaf(self, iid: str) -> None:
        if self.tree.get_children(iid):
            return
        data = self._values.get(iid) or {}
        self.detail_title.configure(text=self._paths.get(iid, ''))
        self._render_detail(data)

    def _render_detail(self, data: Any) -> None:
        text = json.dumps(data, indent=4, ensure_ascii=False, default=str)
        chunks: list[tuple[str, str | None]] = []
        structure = set('{}[],')

        def add(chunk: str, tag: str | None = None) -> None:
            chunks.append((chunk, tag))

        def value_tag(value: str) -> str:
            bare = value.rstrip(',').strip()
            if bare.startswith('"'):
                return 'string'
            if bare and set(bare) <= structure:
                return 'bracket'
            return 'primitive'

        for index, line in enumerate(text.split('\n')):
            if index:
                add('\n')
            content = line.lstrip(' ')
            indent_len = len(line) - len(content)
            level_tag = f'level{(indent_len // 4) % 6}'
            add(' ' * indent_len)
            match = _JSON_KEY_RE.match(content)
            if match:
                key, colon, rest = match.group(1), match.group(2), match.group(3)
                add(key, level_tag)
                add(colon, level_tag)
                add(rest, value_tag(rest))
            else:
                add(content, value_tag(content))

        self.detail.configure(state='normal')
        self.detail.delete('1.0', 'end')
        for chunk, tag in chunks:
            if tag is None:
                self.detail.insert('end', chunk)
            else:
                self.detail.insert('end', chunk, tag)
        self.detail.configure(state='disabled')
        self.detail.yview_moveto(0.0)
        self.detail.xview_moveto(0.0)

    def _move_to(self, iid: str) -> None:
        if not iid:
            return
        self.tree.focus(iid)
        self.tree.selection_set(iid)
        self.tree.see(iid)

    def _scrollbar_callback(self, scrollbar: ttk.Scrollbar) -> Callable[[str, str], None]:
        def update(first: str, last: str) -> None:
            scrollbar.set(first, last)
            self._toggle_scrollbar(scrollbar, first, last)

        return update

    @staticmethod
    def _toggle_scrollbar(scrollbar: ttk.Scrollbar, first: str, last: str) -> None:
        if float(first) <= 0.0 and float(last) >= 1.0:
            scrollbar.grid_remove()
        else:
            scrollbar.grid()

    def _on_click(self, event: Any) -> str:
        iid = self.tree.identify_row(event.y)
        if not iid:
            return 'break'
        self.tree.focus_set()
        self.tree.focus(iid)
        self.tree.selection_set(iid)
        if self.tree.get_children(iid):
            self._toggle_item(iid)
        return 'break'

    def _toggle_item(self, iid: str) -> None:
        self.tree.item(iid, open=not self.tree.item(iid, 'open'))
        self._refresh_tree_texts()

    def _on_enter(self, _event: Any = None) -> str:
        iid = self.tree.focus()
        if iid:
            if self.tree.get_children(iid):
                self._toggle_item(iid)
            else:
                self._show_leaf(iid)
        return 'break'

    def _on_space(self, _event: Any = None) -> str:
        iid = self.tree.focus()
        if iid and self.tree.get_children(iid):
            self._toggle_item(iid)
        return 'break'

    def _on_parent_next_sibling(self, _event: Any = None) -> str:
        iid = self.tree.focus()
        parent = self.tree.parent(iid) if iid else ''
        if parent:
            self._move_to(self.tree.next(parent))
        return 'break'

    def _on_parent(self, _event: Any = None) -> str:
        iid = self.tree.focus()
        if iid:
            parent = self.tree.parent(iid)
            if parent:
                self._move_to(parent)
        return 'break'

    def _on_prev_sibling(self, _event: Any = None) -> str:
        iid = self.tree.focus()
        if iid:
            previous = self.tree.prev(iid)
            self._move_to(previous if previous else self.tree.parent(iid))
        return 'break'

    def _on_next_sibling(self, _event: Any = None) -> str:
        iid = self.tree.focus()
        if iid:
            following = self.tree.next(iid)
            if not following:
                parent = self.tree.parent(iid)
                if parent:
                    following = self.tree.next(parent)
            self._move_to(following)
        return 'break'

    def _on_toggle_siblings(self, _event: Any = None) -> str:
        iid = self.tree.focus()
        if iid:
            siblings = self.tree.get_children(self.tree.parent(iid))
            expandable = [child for child in siblings if self.tree.get_children(child)]
            expand = all(not self.tree.item(child, 'open') for child in expandable)
            for child in expandable:
                self.tree.item(child, open=expand)
            self._refresh_tree_texts()
        return 'break'

    def _bind_scroll(self, widget: Any, wheel_step: int) -> None:
        widget.bind('<Prior>', lambda event: self._scroll_pages(widget, -1))
        widget.bind('<Next>', lambda event: self._scroll_pages(widget, 1))
        widget.bind('<Home>', lambda event: self._scroll_edge(widget, 0.0))
        widget.bind('<End>', lambda event: self._scroll_edge(widget, 1.0))
        widget.bind(
            '<MouseWheel>',
            lambda event: self._scroll_wheel(widget, event, wheel_step),
        )

    def _scroll_pages(self, widget: Any, pages: int) -> str:
        widget.yview_scroll(pages, 'pages')
        return 'break'

    def _scroll_edge(self, widget: Any, fraction: float) -> str:
        widget.yview_moveto(fraction)
        return 'break'

    def _scroll_wheel(self, widget: Any, event: Any, step: int) -> str:
        widget.yview_scroll(-int(event.delta / 120) * step, 'units')
        return 'break'

    def _on_detail_context_menu(self, event: Any) -> str:
        has_selection = bool(self.detail.tag_ranges('sel'))
        self.detail_menu.entryconfigure(0, state='normal' if has_selection else 'disabled')
        try:
            self.detail_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.detail_menu.grab_release()
        return 'break'

    def _copy_detail_selection(self) -> None:
        try:
            text = self.detail.get('sel.first', 'sel.last')
        except tk.TclError:
            return
        self.clipboard_clear()
        self.clipboard_append(text)

    def _on_toggle_theme(self, _event: Any = None) -> str:
        self._set_theme('light' if self._dark else 'dark')
        return 'break'

    def _set_theme(self, theme: str) -> None:
        self._dark = theme == 'dark'
        sv_ttk.set_theme(theme, self)
        self._apply_theme()

    def _on_theme_changed(self, _event: Any = None) -> None:
        self._apply_theme()

    def _on_map(self, event: Any) -> None:
        if event.widget is self:
            self._apply_titlebar_theme()

    def _poll_system_theme(self) -> None:
        theme = _system_theme()
        if theme != self._system_theme:
            self._system_theme = theme
            self._set_theme(theme)
        self.after(1000, self._poll_system_theme)

    def _on_quit(self, _event: Any = None) -> str:
        self.destroy()
        return 'break'

    def _show_window(self) -> None:
        self._apply_titlebar_theme()
        self.deiconify()
        self.update_idletasks()
        self._apply_titlebar_theme()
        self.after(80, self._reveal_window)

    def _reveal_window(self) -> None:
        if sys.platform == 'win32':
            self.attributes('-alpha', 1.0)

    def _apply_titlebar_theme(self) -> None:
        if sys.platform != 'win32':
            return
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        user32.GetAncestor.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        hwnd = user32.GetAncestor(self.winfo_id(), 2)
        if not hwnd:
            return
        dwmapi = ctypes.windll.dwmapi
        dwmapi.DwmSetWindowAttribute.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
        dark_mode = ctypes.c_int(1 if self._dark else 0)
        for attribute in (20, 19):
            if dwmapi.DwmSetWindowAttribute(
                hwnd, attribute, ctypes.byref(dark_mode), ctypes.sizeof(dark_mode)
            ) == 0:
                break
        user32.SetWindowPos(
            hwnd,
            0,
            0,
            0,
            0,
            0,
            0x0001 | 0x0002 | 0x0004 | 0x0020,  # NOSIZE|NOMOVE|NOZORDER|FRAMECHANGED
        )

    def _apply_theme(self) -> None:
        palette = _THEMES['dark' if self._dark else 'light']
        rowheight = tkfont.nametofont('SunValleyBodyFont').metrics('linespace') + 10
        self._style.configure('Treeview', rowheight=rowheight)
        self._style.layout(
            'Treeview.Item',
            [
                (
                    'Treeitem.padding',
                    {
                        'sticky': 'nswe',
                        'children': [
                            ('Treeitem.image', {'side': 'left', 'sticky': ''}),
                            ('Treeitem.text', {'sticky': 'nswe'}),
                        ],
                    },
                )
            ],
        )
        self._style.layout('Treeview', [('Treeview.treearea', {'sticky': 'nswe'})])
        self.configure(bg=palette['window'])
        try:
            self._style.element_create(
                'Cff.Labelframe.border', 'from', 'clam', 'Labelframe.border'
            )
        except tk.TclError:
            pass
        for style_name, color in (
            ('CffLeft.TLabelframe', palette['left_border']),
            ('CffRight.TLabelframe', palette['right_border']),
        ):
            self._style.layout(
                style_name, [('Cff.Labelframe.border', {'sticky': 'nswe'})]
            )
            self._style.configure(
                style_name,
                background=palette['window'],
                bordercolor=color,
                lightcolor=color,
                darkcolor=color,
                borderwidth=3,
                relief='solid',
            )

        self.detail.configure(
            bg=palette['panel'],
            fg=palette['fg'],
            selectbackground=palette['select_bg'],
            selectforeground=palette['select_fg'],
            inactiveselectbackground=palette['select_bg'],
            insertbackground=palette['fg'],
        )
        self.detail_menu.configure(
            bg=palette['menu_bg'],
            fg=palette['fg'],
            activebackground=palette['menu_active_bg'],
            activeforeground=palette['menu_active_fg'],
            disabledforeground=palette['muted'],
            font='SunValleyBodyFont',
            bd=1,
            relief='solid',
            activeborderwidth=0,
        )
        for index, color in enumerate(palette['levels']):
            self.detail.tag_configure(f'level{index}', foreground=color)
            self.tree.tag_configure(f'tree_level{index}', foreground=color)
        self.detail.tag_configure('string', foreground=palette['string'])
        self.detail.tag_configure('primitive', foreground=palette['primitive'])
        self.detail.tag_configure('bracket', foreground=palette['bracket'])
        self._apply_titlebar_theme()

    def run(self) -> None:
        self.mainloop()
