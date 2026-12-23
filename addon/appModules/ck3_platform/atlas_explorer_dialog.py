# -*- coding: UTF-8 -*-
"""Modeless accessible wxPython hierarchical Atlas Explorer dialog for NVDA in CK3."""

from __future__ import annotations

from typing import Callable

import gui
import wx

from ..ck3_core.atlas_explorer import AtlasExplorerModel, AtlasTreeNode


class CK3AtlasExplorerDialog(getattr(wx, "Dialog", object)):
    """Tree-based Continent/Empire/Kingdom/Duchy/County explorer with search and command buttons."""

    def __init__(
        self,
        parent: wx.Window | None,
        model: AtlasExplorerModel,
        *,
        initial_title_id: str = "",
        current_atlas_id: str = "",
        on_action: Callable[[str, str], None],
        on_sync_current: Callable[[], str] | None = None,
        on_closed: Callable[[], None] | None = None,
    ) -> None:
        style = (
            getattr(wx, "DEFAULT_DIALOG_STYLE", 0)
            | getattr(wx, "RESIZE_BORDER", 0)
            | getattr(wx, "STAY_ON_TOP", 0)
        )
        super().__init__(
            parent,
            title="Esploratore Atlante Geografico CK3 (Albero De Jure)",
            style=style,
        )
        self._model = model
        self._current_atlas_id = current_atlas_id or initial_title_id
        self._on_action = on_action
        self._on_sync_current = on_sync_current
        self._on_closed = on_closed
        self._popup_active = False
        self._closing = False
        self._dispatched_choice = False
        self._item_by_node_id: dict[str, object] = {}
        self._loaded_nodes: set[str] = set()
        self._search_results: tuple[AtlasTreeNode, ...] = ()
        self._syncing_selection = False
        self._active_node_id: str = ""

        root_sizer = wx.BoxSizer(wx.VERTICAL)

        # 1) Search box + quick results
        lbl_search = wx.StaticText(self, label="Cerca titolo nell'Atlante")
        self._search_ctrl = wx.TextCtrl(self, style=wx.TE_PROCESS_ENTER)
        self._search_ctrl.SetName("Cerca titolo nell'Atlante")
        root_sizer.Add(lbl_search, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        root_sizer.Add(self._search_ctrl, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

        lbl_results = wx.StaticText(self, label="Risultati ricerca Atlante")
        self._results_list = wx.ListBox(self, size=(840, 110))
        self._results_list.SetName("Risultati ricerca Atlante")
        root_sizer.Add(lbl_results, 0, wx.LEFT | wx.RIGHT, 8)
        root_sizer.Add(self._results_list, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        # 2) Main horizontal split: Tree on left, Details + Command buttons on right
        body_sizer = wx.BoxSizer(wx.HORIZONTAL)

        left_sizer = wx.BoxSizer(wx.VERTICAL)
        lbl_tree = wx.StaticText(self, label="Gerarchia Continenti, Imperi, Regni, Ducati e Contee")
        tree_style = getattr(wx, "TR_DEFAULT_STYLE", 0) | getattr(wx, "TR_HIDE_ROOT", 0)
        self._tree = wx.TreeCtrl(self, size=(430, 340), style=tree_style)
        self._tree.SetName("Albero geografico dell'Atlante")
        left_sizer.Add(lbl_tree, 0, wx.BOTTOM, 4)
        left_sizer.Add(self._tree, 1, wx.EXPAND)
        body_sizer.Add(left_sizer, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)

        right_sizer = wx.BoxSizer(wx.VERTICAL)
        lbl_details = wx.StaticText(self, label="Dettagli titolo e confinanti")
        self._details_ctrl = wx.TextCtrl(
            self,
            value="",
            size=(390, 220),
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_WORDWRAP,
        )
        self._details_ctrl.SetName("Dettagli titolo e confinanti")
        right_sizer.Add(lbl_details, 0, wx.BOTTOM, 4)
        right_sizer.Add(self._details_ctrl, 1, wx.EXPAND | wx.BOTTOM, 8)

        self._btn_center = wx.Button(self, label="Centra in CK3 con Trova Titolo (Invio)")
        self._btn_set_cursor = wx.Button(self, label="Imposta posizione Atlante (Control più Invio)")
        self._btn_sync = wx.Button(self, label="Sincronizza da schermata CK3")
        self._btn_close = wx.Button(self, id=wx.ID_CANCEL, label="Chiudi (Escape)")
        for btn in (self._btn_center, self._btn_set_cursor, self._btn_sync, self._btn_close):
            right_sizer.Add(btn, 0, wx.EXPAND | wx.BOTTOM, 5)
        body_sizer.Add(right_sizer, 1, wx.EXPAND | wx.RIGHT, 8)

        root_sizer.Add(body_sizer, 1, wx.EXPAND | wx.BOTTOM, 8)

        self.SetSizerAndFit(root_sizer)
        self.CentreOnScreen()

        # Populate lazy root tree
        self._root_item = self._tree.AddRoot("Atlante")
        for rn in self._model.root_nodes():
            self._append_tree_node(self._root_item, rn)

        # Bind events
        self._search_ctrl.Bind(wx.EVT_TEXT, self._on_search_changed)
        self._search_ctrl.Bind(wx.EVT_TEXT_ENTER, self._on_enter_from_search)
        self._search_ctrl.Bind(wx.EVT_KEY_DOWN, self._on_key_down)
        self._results_list.Bind(wx.EVT_LISTBOX, self._on_result_selected)
        self._results_list.Bind(wx.EVT_LISTBOX_DCLICK, lambda _e: self._trigger_current("center_in_game"))
        self._results_list.Bind(wx.EVT_KEY_DOWN, self._on_key_down)
        self._tree.Bind(wx.EVT_TREE_ITEM_EXPANDING, self._on_tree_expanding)
        if hasattr(wx, "EVT_TREE_ITEM_EXPANDED"):
            self._tree.Bind(wx.EVT_TREE_ITEM_EXPANDED, self._on_tree_expanded)
        self._tree.Bind(wx.EVT_TREE_SEL_CHANGED, self._on_tree_sel_changed)
        self._tree.Bind(wx.EVT_TREE_ITEM_ACTIVATED, lambda _e: self._trigger_current("center_in_game"))
        self._tree.Bind(wx.EVT_KEY_DOWN, self._on_key_down)
        self._btn_center.Bind(wx.EVT_BUTTON, lambda _e: self._trigger_current("center_in_game"))
        self._btn_set_cursor.Bind(wx.EVT_BUTTON, lambda _e: self._trigger_current("set_atlas_cursor"))
        self._btn_sync.Bind(wx.EVT_BUTTON, self._on_sync_clicked)
        self._btn_close.Bind(wx.EVT_BUTTON, lambda _e: self.Close())
        self.Bind(wx.EVT_CHAR_HOOK, self._on_char_hook)
        self.Bind(wx.EVT_CLOSE, self._on_close)

        if initial_title_id:
            self.select_title(initial_title_id)
        else:
            first_nodes = self._model.root_nodes()
            if first_nodes and first_nodes[0].node_id in self._item_by_node_id:
                item = self._item_by_node_id[first_nodes[0].node_id]
                self._tree.SelectItem(item)
                self._update_details(first_nodes[0].node_id)

    def show_modeless(self, *, focus_tree: bool = True) -> None:
        """Open dialog cleanly via NVDA mainFrame popup lifecycle."""
        if not self._popup_active:
            gui.mainFrame.prePopup()
            self._popup_active = True
        self.Show()
        self.Raise()
        if focus_tree:
            self._tree.SetFocus()
        else:
            self._search_ctrl.SetFocus()

    def _append_tree_node(self, parent_item, node: AtlasTreeNode):
        item = self._tree.AppendItem(parent_item, node.label, data=node)
        self._item_by_node_id[node.node_id] = item
        if node.has_children:
            set_hc = getattr(self._tree, "SetItemHasChildren", None)
            if callable(set_hc):
                set_hc(item, True)
        return item

    def _ensure_children_loaded(self, node_id: str) -> None:
        if node_id in self._loaded_nodes:
            return
        item = self._item_by_node_id.get(node_id)
        if item is None:
            return
        self._loaded_nodes.add(node_id)
        if callable(getattr(self._tree, "DeleteChildren", None)):
            self._tree.DeleteChildren(item)
        children = self._model.children_of(node_id)
        for child in children:
            self._append_tree_node(item, child)
        set_hc = getattr(self._tree, "SetItemHasChildren", None)
        if callable(set_hc):
            set_hc(item, bool(children))

    def _speak_message(self, text: str) -> None:
        msg = (text or "").strip()
        if not msg:
            return
        try:
            import ui  # type: ignore[import-not-found]
            ui.message(msg)
        except Exception:
            return

    def _announce_current_details(self) -> None:
        if self._closing:
            return
        txt = ""
        try:
            txt = str(self._details_ctrl.GetValue() or "").strip()
        except Exception:
            if self._active_node_id:
                txt = self._model.format_details(self._active_node_id, current_atlas_id=self._current_atlas_id)
        if txt:
            self._speak_message(txt)

    def _toggle_expand_node(self, node_id: str) -> bool:
        item = self._item_by_node_id.get(node_id)
        if item is None:
            return False
        is_exp = False
        is_exp_fn = getattr(self._tree, "IsExpanded", None)
        if callable(is_exp_fn):
            try:
                is_exp = bool(is_exp_fn(item))
            except Exception:
                is_exp = False
        if is_exp:
            col_fn = getattr(self._tree, "Collapse", None)
            if callable(col_fn):
                col_fn(item)
            return True
        self._ensure_children_loaded(node_id)
        exp_fn = getattr(self._tree, "Expand", None)
        if callable(exp_fn):
            exp_fn(item)
        return True

    def select_title(self, title_id: str) -> bool:
        """Lazily expand ancestors down to title_id and select it inside the TreeCtrl."""
        chain = self._model.ancestor_chain(title_id)
        if not chain:
            return False
        self._syncing_selection = True
        try:
            for idx, nid in enumerate(chain):
                if idx < len(chain) - 1:
                    self._ensure_children_loaded(nid)
                    item = self._item_by_node_id.get(nid)
                    if item is not None:
                        self._tree.Expand(item)
            target_item = self._item_by_node_id.get(chain[-1])
            if target_item is not None:
                self._tree.SelectItem(target_item)
                self._tree.EnsureVisible(target_item)
                self._update_details(chain[-1])
                return True
        finally:
            self._syncing_selection = False
        return False

    def _selected_title_id(self) -> str:
        if self._active_node_id.startswith("title:"):
            return self._active_node_id.split(":", 1)[1]
        lsel = self._results_list.GetSelection()
        if lsel != wx.NOT_FOUND and 0 <= lsel < len(self._search_results):
            return self._search_results[lsel].title_id
        sel = self._tree.GetSelection()
        if sel and sel.IsOk():
            data = self._tree.GetItemData(sel)
            if isinstance(data, AtlasTreeNode) and data.title_id:
                return data.title_id
        return ""

    def _update_details(self, node_id: str) -> None:
        if self._closing:
            return
        self._active_node_id = node_id
        txt = self._model.format_details(node_id, current_atlas_id=self._current_atlas_id)
        try:
            self._details_ctrl.SetValue(txt)
            has_title = node_id.startswith("title:")
            self._btn_center.Enable(has_title)
            self._btn_set_cursor.Enable(has_title)
        except RuntimeError:
            return

    def _on_tree_expanding(self, event: wx.TreeEvent) -> None:
        if self._closing or not getattr(self, "_tree", None):
            return
        try:
            item = event.GetItem()
            data = self._tree.GetItemData(item) if item and item.IsOk() else None
        except RuntimeError:
            return
        if isinstance(data, AtlasTreeNode) and data.has_children:
            self._ensure_children_loaded(data.node_id)
        skip_fn = getattr(event, "Skip", None)
        if callable(skip_fn):
            skip_fn()

    def _on_tree_expanded(self, event: wx.TreeEvent) -> None:
        if self._closing or not getattr(self, "_tree", None):
            return
        try:
            item = event.GetItem()
            data = self._tree.GetItemData(item) if item and item.IsOk() else None
        except RuntimeError:
            return
        if isinstance(data, AtlasTreeNode) and data.has_children:
            self._ensure_children_loaded(data.node_id)
        skip_fn = getattr(event, "Skip", None)
        if callable(skip_fn):
            skip_fn()

    def _on_tree_sel_changed(self, event: wx.TreeEvent) -> None:
        if self._closing or self._syncing_selection or not getattr(self, "_tree", None):
            return
        try:
            item = event.GetItem()
            data = self._tree.GetItemData(item) if item and item.IsOk() else None
        except RuntimeError:
            return
        if isinstance(data, AtlasTreeNode):
            self._update_details(data.node_id)

    def _on_search_changed(self, _event: wx.Event) -> None:
        if self._closing:
            return
        query = self._search_ctrl.GetValue()
        self._search_results = self._model.search(query, limit=35)
        self._results_list.Set([n.search_display or n.label for n in self._search_results])
        if self._search_results:
            self._results_list.SetSelection(0)
            self._update_details(self._search_results[0].node_id)

    def _on_result_selected(self, _event: wx.Event) -> None:
        if self._closing:
            return
        sel = self._results_list.GetSelection()
        if sel != wx.NOT_FOUND and 0 <= sel < len(self._search_results):
            node = self._search_results[sel]
            if node.title_id:
                self.select_title(node.title_id)

    def _on_enter_from_search(self, _event: wx.Event) -> None:
        if self._closing:
            return
        if self._search_results:
            sel = self._results_list.GetSelection()
            if sel == wx.NOT_FOUND:
                sel = 0
            node = self._search_results[sel]
            if node.title_id:
                self.select_title(node.title_id)
        mode = "set_atlas_cursor" if wx.GetKeyState(wx.WXK_CONTROL) else "center_in_game"
        self._trigger_current(mode)

    def _on_sync_clicked(self, _event: wx.Event) -> None:
        if self._closing or self._on_sync_current is None:
            return
        tid = self._on_sync_current()
        if tid and not self._closing:
            self._current_atlas_id = tid
            self.select_title(tid)
            self._tree.SetFocus()

    def _on_key_down(self, event: wx.KeyEvent) -> None:
        code = event.GetKeyCode()
        if code == wx.WXK_ESCAPE:
            self.Close()
            return
        if (code in (ord("D"), ord("d")) and event.AltDown()) or code == getattr(wx, "WXK_F6", 345):
            self._announce_current_details()
            return
        if event.GetEventObject() is self._tree and code == getattr(wx, "WXK_RIGHT", 316):
            try:
                sel = self._tree.GetSelection()
                data = self._tree.GetItemData(sel) if sel and sel.IsOk() else None
            except RuntimeError:
                data = None
            if isinstance(data, AtlasTreeNode) and data.has_children:
                self._ensure_children_loaded(data.node_id)
            event.Skip()
            return
        if event.GetEventObject() is self._search_ctrl and code == wx.WXK_DOWN:
            if self._search_results:
                if self._results_list.GetSelection() == wx.NOT_FOUND:
                    self._results_list.SetSelection(0)
                self._results_list.SetFocus()
            else:
                self._tree.SetFocus()
            return
        if code in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            mode = "set_atlas_cursor" if event.ControlDown() else "center_in_game"
            self._trigger_current(mode)
            return
        event.Skip()

    def _on_char_hook(self, event: wx.KeyEvent) -> None:
        code = event.GetKeyCode()
        if code == wx.WXK_ESCAPE:
            self.Close()
            return
        if (code in (ord("D"), ord("d")) and event.AltDown()) or code == getattr(wx, "WXK_F6", 345):
            self._announce_current_details()
            return
        event.Skip()

    def _trigger_current(self, mode: str) -> None:
        if self._dispatched_choice:
            return
        tid = self._selected_title_id()
        if not tid:
            if self._active_node_id and not self._active_node_id.startswith("title:"):
                self._toggle_expand_node(self._active_node_id)
            return
        self._dispatched_choice = True
        cb = self._on_action
        self._close_and_cleanup(notify_closed=False)
        cb(tid, mode)

    def _unbind_handlers_safely(self) -> None:
        for ctrl, evt_names in (
            (self._tree, ("EVT_TREE_SEL_CHANGED", "EVT_TREE_ITEM_EXPANDING", "EVT_TREE_ITEM_EXPANDED", "EVT_TREE_ITEM_ACTIVATED")),
            (self._search_ctrl, ("EVT_TEXT", "EVT_TEXT_ENTER")),
            (self._results_list, ("EVT_LISTBOX", "EVT_LISTBOX_DCLICK")),
        ):
            unbind_fn = getattr(ctrl, "Unbind", None)
            if not callable(unbind_fn):
                continue
            for evt_name in evt_names:
                evt = getattr(wx, evt_name, None)
                if evt is None:
                    continue
                try:
                    unbind_fn(evt)
                except Exception:
                    pass

    def _close_and_cleanup(self, *, notify_closed: bool) -> None:
        if self._closing:
            return
        self._closing = True
        self._syncing_selection = True
        self._unbind_handlers_safely()
        if self._popup_active:
            self._popup_active = False
            try:
                gui.mainFrame.postPopup()
            except Exception:
                pass
        closed_cb = self._on_closed
        self._on_closed = None
        try:
            if self.IsShown():
                self.Hide()
        except Exception:
            pass
        try:
            self.Destroy()
        except Exception:
            pass
        if notify_closed and closed_cb is not None and not self._dispatched_choice:
            closed_cb()

    def _on_close(self, _event: wx.CloseEvent) -> None:
        self._close_and_cleanup(notify_closed=True)
