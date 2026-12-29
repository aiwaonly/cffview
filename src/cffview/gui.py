"""Maliang GUI for browsing cffview case settings."""

import re
import sys
import json
import tkinter as tk
from typing import Any
from tkinter import font as tkfont

import maliang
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


class CFFViewGUI(maliang.Tk):
    """Maliang window showing the parsed settings as a scrollable tree."""

    def __init__(self, data: dict[str, Any], file_name: str) -> None:
        _enable_dpi_awareness()
        initial_theme = _system_theme()
        initial_dark = initial_theme == 'dark'
        super().__init__(size=(1200, 760), title=f'cffview - {file_name}')

        self.withdraw()
        if sys.platform == 'win32':
            self.attributes('-alpha', 0.0)
        self.light['bg'] = _THEMES['light']['window']
        self.dark['bg'] = _THEMES['dark']['window']

        self._scale = self.winfo_fpixels('1i') / 96.0
        self._file_name = file_name
        self.geometry(size=(int(1200 * self._scale), int(760 * self._scale)))
        self.minsize(int(720 * self._scale), int(420 * self._scale))
        self.configure(bg=_THEMES[initial_theme]['window'])

        self._values: dict[str, Any] = {}
        self._paths: dict[str, str] = {}
        self._labels: dict[str, str] = {}
        self._depths: dict[str, int] = {}
        self._children: dict[str, list[str]] = {'': []}
        self._parent: dict[str, str] = {}
        self._open: set[str] = set()
        self._next_id = 0
        self._focus = ''
        self._selected = ''
        self._detail_path = 'Details'
        self._detail_scroll = (0.0, 1.0)
        self._system_theme = initial_theme
        self._dark = initial_dark
        self._tree_offset = 0
        self._tree_rect = (0, 0, 1, 1)
        self._tree_scroll_rect = (0, 0, 0, 0)
        self._detail_scroll_rect = (0, 0, 0, 0)
        self._detail_title_x = 0
        self._detail_title_y = 0
        self._detail_title_item: int | None = None
        self._detail_title_mask: int | None = None
        self._detail_window: int | None = None
        self._tree_window: int | None = None
        self._tree_scroll_item: int | None = None
        self._detail_scroll_item: int | None = None
        self._poll_job: str | None = None
        self._drag_mode = ''
        self._last_size = (0, 0)

        self._configure_fonts()
        self.canvas = maliang.Canvas(
            self, auto_update=False, highlightthickness=0, borderwidth=0,
            bg=_THEMES[initial_theme]['window'],
        )
        self.canvas.pack(fill='both', expand=True)
        self.tree_canvas = maliang.Canvas(
            self.canvas, auto_update=False, highlightthickness=0, borderwidth=0,
            bg=_THEMES[initial_theme]['window'],
        )
        self._build_detail()
        self._populate_tree(data)
        self._bind_events()
        self._apply_theme()
        self.bind('<Map>', self._on_map, add='+')
        self.protocol('WM_DELETE_WINDOW', self._on_quit)
        self._poll_job = self.after(1000, self._poll_system_theme)
        self.after_idle(self._show_window)

    def _configure_fonts(self) -> None:
        families = set(tkfont.families(self))
        family = next(
            (name for name in ('Segoe UI', 'Microsoft YaHei UI', 'Noto Sans', 'DejaVu Sans')
             if name in families),
            tkfont.nametofont('TkDefaultFont').actual('family'),
        )
        mono = next(
            (name for name in ('Cascadia Mono', 'Consolas', 'DejaVu Sans Mono', 'Courier New')
             if name in families),
            tkfont.nametofont('TkFixedFont').actual('family'),
        )
        self._tree_font = tkfont.Font(
            root=self, family=family, size=-round(16 * self._scale)
        )
        self._title_font = tkfont.Font(
            root=self, family=family, size=-round(13 * self._scale)
        )
        self._detail_font = tkfont.Font(root=self, family=mono, size=12)
        self._row_height = self._tree_font.metrics('linespace') + round(8 * self._scale)
        self._tree_indent = round(18 * self._scale)
        space_width = max(1, self._tree_font.measure(' '))
        self._leaf_prefix = ' ' * max(1, round(self._tree_font.measure('▸ ') / space_width))

    def _build_detail(self) -> None:
        self.detail = tk.Text(
            self.canvas,
            wrap='word',
            state='disabled',
            borderwidth=0,
            highlightthickness=0,
            padx=10,
            pady=8,
            font=self._detail_font,
            relief='flat',
            undo=False,
        )
        self.detail_menu = tk.Menu(self.detail, tearoff=0)
        self.detail_menu.add_command(label='  Copy  ', command=self._copy_detail_selection)
        self.detail_menu.add_command(label='  Copy All  ', command=self._copy_detail_all)
        self.detail_menu.add_command(label='  Select All  ', command=self._select_detail_all)
        self.detail.configure(state='normal')
        self.detail.insert('end', 'Select a leaf node to view details.', 'primitive')
        self.detail.configure(state='disabled')

    def theme(
        self, value: str, *, include_children: bool = True, include_canvases: bool = True
    ) -> None:
        """Apply a theme without maliang's construction-time update() mapping the window early."""
        self.configure(bg=getattr(self, value)['bg'])
        if hasattr(self, '_dark'):
            self._system_theme = value
            self._dark = value == 'dark'
            self._apply_theme()

    # ----- tree data -------------------------------------------------------

    def _insert_node(self, parent: str, label: str, value: Any) -> str:
        self._next_id += 1
        iid = f'node{self._next_id}'
        parent_path = self._paths.get(parent, '')
        path = f'{parent_path} > {label}' if parent_path else label
        self._children.setdefault(parent, []).append(iid)
        self._children[iid] = []
        self._parent[iid] = parent
        self._labels[iid] = label
        self._depths[iid] = self._depths.get(parent, -1) + 1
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

    def _visible_nodes(self) -> list[str]:
        result: list[str] = []

        def walk(parent: str) -> None:
            for iid in self._children.get(parent, ()):
                result.append(iid)
                if iid in self._open and self._children[iid]:
                    walk(iid)

        walk('')
        return result

    def _clamp_tree_scroll(self, count: int) -> None:
        total = count * self._row_height
        max_offset = max(0, total - self._tree_rect[3])
        self._tree_offset = max(0, min(self._tree_offset, max_offset))

    # ----- drawing ---------------------------------------------------------

    def _fit_title(self, text: str, max_width: int) -> str:
        if self._title_font.measure(text) <= max_width:
            return text
        while len(text) > 1 and self._title_font.measure(text + '…') > max_width:
            text = text[:-1]
        return text + '…'

    def _render_layout(self) -> None:
        canvas = self.canvas
        canvas.delete('all')
        self._detail_window = None
        self._tree_window = None
        self._detail_title_item = None
        self._detail_title_mask = None
        self._tree_scroll_item = None
        self._detail_scroll_item = None

        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width <= 1 or height <= 1:
            return
        self._last_size = (width, height)
        palette = _THEMES['dark' if self._dark else 'light']
        scale = self._scale
        margin = round(20 * scale)
        top = max(round(14 * scale), self._title_font.metrics('linespace') // 2 + round(4 * scale))
        bottom = height - margin
        gap = round(10 * scale)
        content_width = max(1, width - 2 * margin)
        left_width = max(1, int((content_width - gap) * 2 / 5))
        left = margin
        right = left + left_width + gap
        right_width = max(1, width - margin - right)
        self._left_panel = (left, top, left + left_width, bottom)
        self._right_panel = (right, top, width - margin, bottom)

        border_width = max(2, round(2 * scale))
        caption = self._title_font.metrics('linespace')
        inner_top = top + caption // 2 + round(7 * scale)
        pad = round(10 * scale)
        scroll_width = round(12 * scale)

        for (x0, y0, x1, y1), color in (
            (self._left_panel, palette['left_border']),
            (self._right_panel, palette['right_border']),
        ):
            canvas.create_rectangle(
                x0, y0, x1, y1, fill=palette['panel'], outline=color, width=border_width,
            )

        title_x = left + round(16 * scale)
        title_mask = round(10 * scale)
        title = self._fit_title(self._file_name, left_width - 2 * round(16 * scale))
        canvas.create_rectangle(
            title_x - title_mask, top - round(9 * scale),
            title_x + self._title_font.measure(title) + title_mask, top + round(9 * scale),
            fill=palette['panel'], outline='',
        )
        canvas.create_text(
            title_x, top, text=title, anchor='w', font=self._title_font, fill=palette['fg'],
        )

        self._detail_title_x = right + round(16 * scale)
        self._detail_title_y = top
        self._detail_title_mask = canvas.create_rectangle(
            0, 0, 0, 0, fill=palette['panel'], outline='',
        )
        self._detail_title_item = canvas.create_text(
            self._detail_title_x, top, text='', anchor='w', font=self._title_font,
            fill=palette['fg'],
        )
        self._update_detail_title()

        self._tree_rect = (
            left + pad, inner_top,
            max(1, left_width - 2 * pad - scroll_width),
            max(1, bottom - pad - inner_top),
        )
        self._tree_scroll_rect = (
            left + left_width - pad - scroll_width, inner_top, scroll_width,
            self._tree_rect[3],
        )
        detail_x = right + pad
        detail_y = inner_top
        detail_width = max(1, right_width - 2 * pad - scroll_width)
        detail_height = max(1, bottom - pad - inner_top)
        self._detail_scroll_rect = (
            right + right_width - pad - scroll_width, detail_y, scroll_width, detail_height,
        )
        self._detail_window = canvas.create_window(
            detail_x, detail_y, anchor='nw', window=self.detail,
            width=detail_width, height=detail_height,
        )
        self._tree_window = canvas.create_window(
            self._tree_rect[0], self._tree_rect[1], anchor='nw', window=self.tree_canvas,
            width=self._tree_rect[2], height=self._tree_rect[3],
        )

        self._tree_scroll_item = canvas.create_line(
            0, 0, 0, 0, fill=palette['muted'], width=max(3, round(3 * scale)),
            capstyle='round', state='hidden',
        )
        self._detail_scroll_item = canvas.create_line(
            0, 0, 0, 0, fill=palette['muted'], width=max(3, round(3 * scale)),
            capstyle='round', state='hidden',
        )
        self._draw_tree_rows()
        self._on_detail_yscroll(*self._detail_scroll)

    def _update_detail_title(self) -> None:
        item = self._detail_title_item
        mask = self._detail_title_mask
        if item is None or mask is None:
            return
        x = self._detail_title_x
        y = self._detail_title_y
        max_width = self._right_panel[2] - x - round(16 * self._scale)
        text = self._fit_title(self._detail_path, max(1, max_width))
        self.canvas.itemconfigure(item, text=text)
        pad = round(10 * self._scale)
        self.canvas.coords(
            mask, x - pad, y - round(9 * self._scale),
            x + self._title_font.measure(text) + pad, y + round(9 * self._scale),
        )

    def _draw_tree_rows(self) -> None:
        canvas = self.tree_canvas
        canvas.delete('tree_row')
        nodes = self._visible_nodes()
        self._clamp_tree_scroll(len(nodes))
        if self._tree_rect[2] <= 1:
            return
        palette = _THEMES['dark' if self._dark else 'light']
        _x, _y, width, height = self._tree_rect
        row_height = self._row_height
        first = int(self._tree_offset // row_height)
        last = min(len(nodes), int((self._tree_offset + height - 1) // row_height) + 2)
        for index in range(first, last):
            iid = nodes[index]
            depth = self._depths[iid]
            row_y = index * row_height - self._tree_offset
            if iid == self._selected:
                canvas.create_rectangle(
                    0, row_y, width, row_y + row_height,
                    fill=palette['select_bg'], outline='', tags='tree_row',
                )
            if self._children[iid]:
                marker = '▾' if iid in self._open else '▸'
                text = f'{marker} {self._labels[iid]}'
            else:
                text = f'{self._leaf_prefix}{self._labels[iid]}'
            canvas.create_text(
                round(4 * self._scale) + depth * self._tree_indent,
                row_y + row_height / 2,
                text=text, anchor='w', font=self._tree_font,
                fill=palette['levels'][depth % 6], tags='tree_row',
            )
        self._update_tree_scrollbar(len(nodes))

    def _update_tree_scrollbar(self, count: int) -> None:
        item = self._tree_scroll_item
        if item is None:
            return
        view_height = self._tree_rect[3]
        total = count * self._row_height
        if total <= view_height:
            self.canvas.itemconfigure(item, state='hidden')
            return
        sx, sy, sw, sh = self._tree_scroll_rect
        top = sy + sh * self._tree_offset / total
        bottom = sy + sh * (self._tree_offset + view_height) / total
        self.canvas.coords(item, sx + sw / 2, top, sx + sw / 2, bottom)
        self.canvas.itemconfigure(item, state='normal')

    def _on_detail_yscroll(self, first: Any, last: Any) -> None:
        try:
            first_f = float(first)
            last_f = float(last)
        except (TypeError, ValueError):
            return
        self._detail_scroll = (first_f, last_f)
        item = self._detail_scroll_item
        if item is None:
            return
        if last_f - first_f >= 0.999 or self._detail_scroll_rect[3] <= 1:
            self.canvas.itemconfigure(item, state='hidden')
            return
        sx, sy, sw, sh = self._detail_scroll_rect
        self.canvas.coords(
            item, sx + sw / 2, sy + sh * first_f, sx + sw / 2, sy + sh * last_f,
        )
        self.canvas.itemconfigure(item, state='normal')

    # ----- events ----------------------------------------------------------

    def _bind_events(self) -> None:
        canvas = self.canvas
        canvas.bind('<Configure>', self._on_resize)
        canvas.bind('<Button-1>', self._on_click)
        canvas.bind('<B1-Motion>', self._on_drag)
        canvas.bind('<ButtonRelease-1>', self._on_release)
        tree = self.tree_canvas
        tree.bind('<Button-1>', self._on_tree_click)
        tree.bind('<Return>', self._on_enter)
        tree.bind('<space>', self._on_space)
        tree.bind('<Shift-Left>', self._on_parent)
        tree.bind('<Shift-Right>', self._on_parent_next_sibling)
        tree.bind('<Up>', self._on_prev_item)
        tree.bind('<Down>', self._on_next_item)
        tree.bind('<Left>', self._on_left)
        tree.bind('<Right>', self._on_right)
        tree.bind('<Shift-Up>', self._on_prev_sibling)
        tree.bind('<Shift-Down>', self._on_next_sibling)
        tree.bind('<Shift-space>', self._on_toggle_siblings)
        tree.bind('<Prior>', lambda _event: self._scroll_tree_pages(-1))
        tree.bind('<Next>', lambda _event: self._scroll_tree_pages(1))
        tree.bind('<Home>', lambda _event: self._scroll_tree_edge(0.0))
        tree.bind('<End>', lambda _event: self._scroll_tree_edge(1.0))
        tree.bind('<MouseWheel>', self._on_tree_wheel)
        try:
            tree.bind('<TouchpadScroll>', self._on_tree_touchpad)
        except tk.TclError:
            pass
        tree.bind('<KeyPress-d>', self._on_toggle_theme)
        tree.bind('<KeyPress-q>', self._on_quit)

        self.detail.bind('<Prior>', lambda _event: self._scroll_detail_pages(-1))
        self.detail.bind('<Next>', lambda _event: self._scroll_detail_pages(1))
        self.detail.bind('<Home>', lambda _event: self._scroll_detail_edge(0.0))
        self.detail.bind('<End>', lambda _event: self._scroll_detail_edge(1.0))
        self.detail.bind('<MouseWheel>', self._on_detail_wheel)
        self.detail.bind('<Button-3>', self._on_detail_context_menu)
        self.detail.bind('<Control-c>', self._on_detail_copy)
        self.detail.bind('<Control-C>', self._on_detail_copy)
        self.detail.bind('<Control-a>', self._on_detail_select_all)
        self.detail.bind('<Control-A>', self._on_detail_select_all)
        self.detail.bind('<KeyPress-d>', self._on_toggle_theme)
        self.detail.bind('<KeyPress-q>', self._on_quit)
        self.detail.configure(yscrollcommand=self._on_detail_yscroll)

    def _on_resize(self, event: Any) -> None:
        if (event.width, event.height) != self._last_size:
            self._render_layout()

    def _in_rect(self, x: float, y: float, rect: tuple[int, int, int, int]) -> bool:
        rx, ry, rw, rh = rect
        return rx <= x < rx + rw and ry <= y < ry + rh

    def _on_click(self, event: Any) -> str:
        if self._in_rect(event.x, event.y, self._tree_scroll_rect):
            self._drag_mode = 'tree'
            self._scroll_tree_to_y(event.y)
            return 'break'
        if (self._detail_scroll[1] - self._detail_scroll[0] < 0.999
                and self._in_rect(event.x, event.y, self._detail_scroll_rect)):
            self._drag_mode = 'detail'
            self._scroll_detail_to_y(event.y)
            return 'break'
        return ''

    def _on_tree_click(self, event: Any) -> str:
        nodes = self._visible_nodes()
        index = int((event.y + self._tree_offset) // self._row_height)
        if 0 <= index < len(nodes):
            iid = nodes[index]
            self.tree_canvas.focus_set()
            self._select(iid)
            if self._children[iid]:
                self._toggle_item(iid)
        return 'break'

    def _on_drag(self, event: Any) -> None:
        if self._drag_mode == 'tree':
            self._scroll_tree_to_y(event.y)
        elif self._drag_mode == 'detail':
            self._scroll_detail_to_y(event.y)

    def _on_release(self, _event: Any) -> None:
        self._drag_mode = ''

    def _scroll_tree_to_y(self, y: int) -> None:
        _sx, sy, _sw, sh = self._tree_scroll_rect
        fraction = max(0.0, min(1.0, (y - sy) / max(1, sh)))
        count = len(self._visible_nodes())
        max_offset = max(0, count * self._row_height - self._tree_rect[3])
        self._tree_offset = round(fraction * max_offset)
        self._draw_tree_rows()

    def _scroll_detail_to_y(self, y: int) -> None:
        _sx, sy, _sw, sh = self._detail_scroll_rect
        fraction = max(0.0, min(1.0, (y - sy) / max(1, sh)))
        self.detail.yview_moveto(fraction)

    def _select(self, iid: str) -> None:
        if not iid:
            return
        self._focus = iid
        self._selected = iid
        if not self._children[iid]:
            self._show_leaf(iid)
        self._see(iid)
        self._draw_tree_rows()

    def _show_leaf(self, iid: str) -> None:
        if self._children[iid]:
            return
        self._detail_path = self._paths.get(iid, '')
        self._update_detail_title()
        self._render_detail(self._values.get(iid) or {})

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
        self._on_detail_yscroll(*self.detail.yview())

    def _see(self, iid: str) -> None:
        nodes = self._visible_nodes()
        if iid not in nodes:
            return
        index = nodes.index(iid)
        row_top = index * self._row_height
        view_height = self._tree_rect[3]
        if row_top < self._tree_offset:
            self._tree_offset = row_top
        elif row_top + self._row_height > self._tree_offset + view_height:
            self._tree_offset = row_top + self._row_height - view_height
        self._clamp_tree_scroll(len(nodes))

    def _toggle_item(self, iid: str) -> None:
        if not self._children[iid]:
            return
        if iid in self._open:
            self._open.remove(iid)
        else:
            self._open.add(iid)
        self._clamp_tree_scroll(len(self._visible_nodes()))
        self._draw_tree_rows()

    def _on_enter(self, _event: Any = None) -> str:
        if self._focus:
            if self._children[self._focus]:
                self._toggle_item(self._focus)
            else:
                self._show_leaf(self._focus)
        return 'break'

    def _on_space(self, _event: Any = None) -> str:
        if self._focus and self._children[self._focus]:
            self._toggle_item(self._focus)
        return 'break'

    def _move_to(self, iid: str) -> None:
        if iid:
            self._select(iid)

    def _on_prev_item(self, _event: Any = None) -> str:
        nodes = self._visible_nodes()
        if not nodes:
            return 'break'
        if not self._focus:
            self._move_to(nodes[0])
            return 'break'
        try:
            index = nodes.index(self._focus)
        except ValueError:
            return 'break'
        if index > 0:
            self._move_to(nodes[index - 1])
        return 'break'

    def _on_next_item(self, _event: Any = None) -> str:
        nodes = self._visible_nodes()
        if not nodes:
            return 'break'
        if not self._focus:
            self._move_to(nodes[0])
            return 'break'
        try:
            index = nodes.index(self._focus)
        except ValueError:
            return 'break'
        if index + 1 < len(nodes):
            self._move_to(nodes[index + 1])
        return 'break'

    def _on_left(self, _event: Any = None) -> str:
        if not self._focus:
            return 'break'
        iid = self._focus
        if self._children[iid] and iid in self._open:
            self._toggle_item(iid)
        else:
            parent = self._parent.get(iid, '')
            if parent:
                self._move_to(parent)
        return 'break'

    def _on_right(self, _event: Any = None) -> str:
        if not self._focus:
            return 'break'
        children = self._children[self._focus]
        if not children:
            return 'break'
        if self._focus in self._open:
            self._move_to(children[0])
        else:
            self._toggle_item(self._focus)
        return 'break'

    def _next_sibling(self, iid: str) -> str:
        siblings = self._children.get(self._parent.get(iid, ''), [])
        try:
            index = siblings.index(iid)
        except ValueError:
            return ''
        return siblings[index + 1] if index + 1 < len(siblings) else ''

    def _on_parent_next_sibling(self, _event: Any = None) -> str:
        parent = self._parent.get(self._focus, '')
        if parent:
            self._move_to(self._next_sibling(parent))
        return 'break'

    def _on_parent(self, _event: Any = None) -> str:
        parent = self._parent.get(self._focus, '')
        if parent:
            self._move_to(parent)
        return 'break'

    def _on_prev_sibling(self, _event: Any = None) -> str:
        if not self._focus:
            return 'break'
        siblings = self._children.get(self._parent.get(self._focus, ''), [])
        try:
            index = siblings.index(self._focus)
        except ValueError:
            return 'break'
        self._move_to(siblings[index - 1] if index > 0 else self._parent.get(self._focus, ''))
        return 'break'

    def _on_next_sibling(self, _event: Any = None) -> str:
        following = self._next_sibling(self._focus)
        if not following:
            parent = self._parent.get(self._focus, '')
            if parent:
                following = self._next_sibling(parent)
        self._move_to(following)
        return 'break'

    def _on_toggle_siblings(self, _event: Any = None) -> str:
        if self._focus:
            siblings = self._children.get(self._parent.get(self._focus, ''), [])
            expandable = [iid for iid in siblings if self._children[iid]]
            expand = all(iid not in self._open for iid in expandable)
            if expand:
                self._open.update(expandable)
            else:
                self._open.difference_update(expandable)
            self._clamp_tree_scroll(len(self._visible_nodes()))
            self._draw_tree_rows()
        return 'break'

    def _scroll_tree_pixels(self, delta: float) -> None:
        self._tree_offset = max(0.0, self._tree_offset + delta)
        self._clamp_tree_scroll(len(self._visible_nodes()))
        self._draw_tree_rows()

    def _scroll_tree_pages(self, pages: int) -> str:
        page = max(self._row_height, self._tree_rect[3] - self._row_height)
        self._scroll_tree_pixels(pages * page)
        return 'break'

    def _scroll_tree_edge(self, fraction: float) -> str:
        count = len(self._visible_nodes())
        max_offset = max(0, count * self._row_height - self._tree_rect[3])
        self._tree_offset = round(max_offset * fraction)
        self._draw_tree_rows()
        return 'break'

    def _on_tree_wheel(self, event: Any) -> str:
        # Precision touchpads send wheel deltas smaller than one 120-unit notch.
        self._scroll_tree_pixels(-event.delta * self._row_height / 40)
        return 'break'

    @staticmethod
    def _touchpad_deltas(value: int) -> tuple[int, int]:
        value &= 0xFFFFFFFF
        delta_x = value >> 16
        delta_y = value & 0xFFFF
        if delta_x >= 0x8000:
            delta_x -= 0x10000
        if delta_y >= 0x8000:
            delta_y -= 0x10000
        return delta_x, delta_y

    def _on_tree_touchpad(self, event: Any) -> str:
        _delta_x, delta_y = self._touchpad_deltas(event.delta)
        if delta_y:
            self._scroll_tree_pixels(-round(delta_y * self._scale))
        return 'break'

    def _scroll_detail_pages(self, pages: int) -> str:
        self.detail.yview_scroll(pages, 'pages')
        return 'break'

    def _scroll_detail_edge(self, fraction: float) -> str:
        self.detail.yview_moveto(fraction)
        return 'break'

    def _on_detail_wheel(self, event: Any) -> str:
        self.detail.yview_scroll(-int(event.delta / 120) * 3, 'units')
        return 'break'

    def _on_detail_context_menu(self, event: Any) -> str:
        has_selection = bool(self.detail.tag_ranges('sel'))
        self.detail_menu.entryconfigure(0, state='normal' if has_selection else 'disabled')
        try:
            self.detail_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.detail_menu.grab_release()
        return 'break'

    def _on_detail_copy(self, _event: Any = None) -> str:
        self._copy_detail_selection()
        return 'break'

    def _on_detail_select_all(self, _event: Any = None) -> str:
        self._select_detail_all()
        return 'break'

    def _copy_detail_selection(self) -> None:
        try:
            text = self.detail.get('sel.first', 'sel.last')
        except tk.TclError:
            return
        self.clipboard_clear()
        self.clipboard_append(text)

    def _copy_detail_all(self) -> None:
        text = self.detail.get('1.0', 'end-1c')
        self.clipboard_clear()
        self.clipboard_append(text)

    def _select_detail_all(self) -> None:
        self.detail.configure(state='normal')
        self.detail.tag_remove('sel', '1.0', 'end')
        self.detail.tag_add('sel', '1.0', 'end-1c')
        self.detail.mark_set('insert', '1.0')
        self.detail.configure(state='disabled')

    # ----- theme and window -------------------------------------------------

    def _set_theme(self, theme: str) -> None:
        self._dark = theme == 'dark'
        self._apply_theme()

    def _on_toggle_theme(self, _event: Any = None) -> str:
        self._set_theme('light' if self._dark else 'dark')
        return 'break'

    def _poll_system_theme(self) -> None:
        self._poll_job = None
        theme = _system_theme()
        if theme != self._system_theme:
            self._system_theme = theme
            self._set_theme(theme)
        self._poll_job = self.after(1000, self._poll_system_theme)

    def _on_quit(self, _event: Any = None) -> str:
        self.destroy()
        return 'break'

    def destroy(self) -> None:
        if self._poll_job is not None:
            self.after_cancel(self._poll_job)
            self._poll_job = None
        super().destroy()

    def _on_map(self, event: Any) -> None:
        if event.widget is self:
            self._apply_titlebar_theme()

    def _show_window(self) -> None:
        self._apply_titlebar_theme()
        self.deiconify()
        self.update_idletasks()
        self._apply_titlebar_theme()
        self.tree_canvas.focus_set()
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
        palette = _THEMES['dark' if self._dark else 'light']
        for attribute, color in (
            (35, palette['window']),  # DWMWA_CAPTION_COLOR
            (36, palette['fg']),  # DWMWA_TEXT_COLOR
            (34, palette['window']),  # DWMWA_BORDER_COLOR
        ):
            red, green, blue = (int(color[index:index + 2], 16) for index in (1, 3, 5))
            colorref = ctypes.c_int(red | (green << 8) | (blue << 16))
            dwmapi.DwmSetWindowAttribute(
                hwnd, attribute, ctypes.byref(colorref), ctypes.sizeof(colorref)
            )
        user32.SetWindowPos(
            hwnd,
            0,
            0,
            0,
            0,
            0,
            0x0001 | 0x0002 | 0x0004 | 0x0020,
        )

    def _apply_theme(self) -> None:
        palette = _THEMES['dark' if self._dark else 'light']
        self.configure(bg=palette['window'])
        self.canvas.configure(bg=palette['window'])
        self.tree_canvas.configure(bg=palette['window'])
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
            font=self._tree_font,
            bd=1,
            relief='solid',
            activeborderwidth=0,
        )
        for index, color in enumerate(palette['levels']):
            self.detail.tag_configure(f'level{index}', foreground=color)
        self.detail.tag_configure('string', foreground=palette['string'])
        self.detail.tag_configure('primitive', foreground=palette['primitive'])
        self.detail.tag_configure('bracket', foreground=palette['bracket'])
        self._render_layout()
        self._apply_titlebar_theme()

    def run(self) -> None:
        self.mainloop()
