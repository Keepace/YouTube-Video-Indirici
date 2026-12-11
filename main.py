"""Modern ve kullanıcı dostu masaüstü YouTube & TikTok Video İndirici uygulaması."""

from __future__ import annotations

import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from downloader import (
    FORMAT_OPTIONS,
    BatchResult,
    DownloaderError,
    ProgressUpdate,
    download_batch,
    download_playlist,
    get_default_download_dir,
    is_ffmpeg_available,
    parse_media_urls,
)

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

TEXT_PRIMARY = "#F3F4F6"
TEXT_MUTED = "#9CA3AF"
COLOR_SUCCESS = "#22C55E"
COLOR_WARNING = "#F59E0B"
COLOR_ERROR = "#EF4444"

PLATFORM_THEMES = {
    "YouTube": {
        "key": "youtube",
        "title": "YouTube Video İndirici",
        "subtitle": "Videoları yüksek kalitede MP4 veya MP3 olarak indirin",
        "url_label": "Video Bağlantısı",
        "url_hint": "Çoklu indirme için her linkin sonuna virgül (,) koyun",
        "placeholder": "https://www.youtube.com/watch?v=... (veya link1, link2,)",
        "folder_placeholder": "Klasör adı (boş bırakılırsa otomatik ad oluşturulur)",
        "ready_status": "Hazır • Bir YouTube bağlantısı yapıştırıp İndir'e basın.",
        "bg": "#0F1117",
        "card": "#181C26",
        "card_border": "#262C3D",
        "input_bg": "#11141C",
        "input_disabled_bg": "#141720",
        "input_border": "#2E364A",
        "secondary_btn": "#252B3B",
        "secondary_btn_hover": "#323A4F",
        "accent": "#E11D48",
        "accent_hover": "#BE123C",
        "progress": "#E11D48",
    },
    "TikTok": {
        "key": "tiktok",
        "title": "TikTok Video İndirici",
        "subtitle": "TikTok videolarını filigransız MP4 veya MP3 olarak indirin",
        "url_label": "Video Bağlantısı",
        "url_hint": "Çoklu indirme için her linkin sonuna virgül (,) koyun",
        "placeholder": "https://www.tiktok.com/@kullanici/video/... (veya link1, link2,)",
        "folder_placeholder": "Klasör adı (boş bırakılırsa otomatik ad oluşturulur)",
        "ready_status": "Hazır • Bir TikTok bağlantısı yapıştırıp İndir'e basın.",
        "bg": "#081016",
        "card": "#0F1A22",
        "card_border": "#1D3342",
        "input_bg": "#0A131A",
        "input_disabled_bg": "#0D161E",
        "input_border": "#233E4F",
        "secondary_btn": "#172936",
        "secondary_btn_hover": "#20384A",
        "accent": "#0891B2",
        "accent_hover": "#0E7490",
        "progress": "#00D8D6",
    },
    "Oynatma Listesi": {
        "key": "playlist",
        "title": "Oynatma Listesi İndirici",
        "subtitle": "YouTube oynatma listesindeki tüm videoları tek seferde indirin",
        "url_label": "Oynatma Listesi Bağlantısı",
        "url_hint": "Liste linkini yapıştırın (birden fazla liste için virgül koyun)",
        "placeholder": "https://www.youtube.com/playlist?list=...",
        "folder_placeholder": "Klasör adı (boşsa oynatma listesi adıyla oluşturulur)",
        "ready_status": "Hazır • Bir YouTube oynatma listesi bağlantısı yapıştırıp İndir'e basın.",
        "bg": "#0E0D17",
        "card": "#181629",
        "card_border": "#2D284A",
        "input_bg": "#11101E",
        "input_disabled_bg": "#141221",
        "input_border": "#38315C",
        "secondary_btn": "#262240",
        "secondary_btn_hover": "#342E57",
        "accent": "#7C3AED",
        "accent_hover": "#6D28D9",
        "progress": "#A78BFA",
    },
}


def shorten_path(path: Path, max_chars: int = 46) -> str:
    """Uzun klasör yollarını arayüzde taşmayacak şekilde kısaltır."""
    text = str(path)
    if len(text) <= max_chars:
        return text
    return f"...{text[-(max_chars - 3):]}"


class YouTubeDownloaderApp(ctk.CTk):
    """YouTube ve TikTok sekmeli masaüstü video indirme penceresi."""

    def __init__(self) -> None:
        super().__init__()

        self._active_tab: str = "YouTube"
        theme = PLATFORM_THEMES[self._active_tab]

        self.title(theme["title"])
        self.geometry("700x695")
        self.minsize(640, 665)
        self.configure(fg_color=theme["bg"])

        icon_path = Path(__file__).resolve().parent / "app.ico"
        if icon_path.exists():
            try:
                self.iconbitmap(str(icon_path))
            except tk.TclError:
                pass

        default_dir = get_default_download_dir()
        self._tab_states: dict[str, dict] = {
            name: {
                "urls": "",
                "format": FORMAT_OPTIONS[0],
                "dir": default_dir,
                "create_folder": False,
                "folder_name": "",
            }
            for name in PLATFORM_THEMES
        }

        self._download_dir: Path = default_dir
        self._is_downloading: bool = False
        self._closing: bool = False
        self._ffmpeg_ok: bool = is_ffmpeg_available()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._build_ui()
        self._apply_theme(self._active_tab)

    def _build_ui(self) -> None:
        """Tüm arayüz bileşenlerini oluşturur ve yerleştirir."""
        theme = PLATFORM_THEMES[self._active_tab]

        container = ctk.CTkFrame(self, fg_color="transparent")
        container.pack(fill="both", expand=True, padx=28, pady=22)

        # Üst Sekme Çubuğu (YouTube / TikTok) ve FFmpeg Durumu
        top_bar = ctk.CTkFrame(container, fg_color="transparent")
        top_bar.pack(fill="x", pady=(0, 14))

        self.tab_switcher = ctk.CTkSegmentedButton(
            top_bar,
            values=list(PLATFORM_THEMES.keys()),
            height=36,
            corner_radius=10,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            fg_color=theme["card"],
            selected_color=theme["accent"],
            selected_hover_color=theme["accent_hover"],
            unselected_color=theme["card"],
            unselected_hover_color=theme["secondary_btn"],
            text_color=TEXT_PRIMARY,
            command=self._on_tab_change,
        )
        self.tab_switcher.set(self._active_tab)
        self.tab_switcher.pack(side="left")

        ffmpeg_text = "FFmpeg Hazır" if self._ffmpeg_ok else "FFmpeg Eksik"
        ffmpeg_fg = "#142E22" if self._ffmpeg_ok else "#332512"
        ffmpeg_tc = COLOR_SUCCESS if self._ffmpeg_ok else COLOR_WARNING
        self.ffmpeg_badge = ctk.CTkLabel(
            top_bar,
            text=f"● {ffmpeg_text}",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=ffmpeg_tc,
            fg_color=ffmpeg_fg,
            corner_radius=12,
            padx=12,
            pady=5,
        )
        self.ffmpeg_badge.pack(side="right", pady=2)

        # Başlık Alanı
        header = ctk.CTkFrame(container, fg_color="transparent")
        header.pack(fill="x", pady=(0, 16))

        self.header_title_label = ctk.CTkLabel(
            header,
            text=theme["title"],
            font=ctk.CTkFont(family="Segoe UI", size=24, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        )
        self.header_title_label.pack(anchor="w")

        self.header_subtitle_label = ctk.CTkLabel(
            header,
            text=theme["subtitle"],
            font=ctk.CTkFont(family="Segoe UI", size=13),
            text_color=TEXT_MUTED,
            anchor="w",
        )
        self.header_subtitle_label.pack(anchor="w", pady=(2, 0))

        # Kart 1: Bağlantı Girişi
        self.url_card = ctk.CTkFrame(
            container,
            fg_color=theme["card"],
            border_color=theme["card_border"],
            border_width=1,
            corner_radius=12,
        )
        self.url_card.pack(fill="x", pady=(0, 14))

        url_header = ctk.CTkFrame(self.url_card, fg_color="transparent")
        url_header.pack(fill="x", padx=18, pady=(14, 8))

        self.url_title_label = ctk.CTkLabel(
            url_header,
            text=theme["url_label"],
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color=TEXT_PRIMARY,
        )
        self.url_title_label.pack(side="left")

        self.url_hint_label = ctk.CTkLabel(
            url_header,
            text=theme["url_hint"],
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_MUTED,
        )
        self.url_hint_label.pack(side="right")

        url_row = ctk.CTkFrame(self.url_card, fg_color="transparent")
        url_row.pack(fill="x", padx=18, pady=(0, 16))

        self.url_entry = ctk.CTkEntry(
            url_row,
            placeholder_text=theme["placeholder"],
            height=40,
            fg_color=theme["input_bg"],
            border_color=theme["input_border"],
            border_width=1,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=13),
            text_color=TEXT_PRIMARY,
        )
        self.url_entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.url_entry.bind("<Return>", lambda _event: self._start_download())

        self.paste_btn = ctk.CTkButton(
            url_row,
            text="Yapıştır",
            width=96,
            height=40,
            corner_radius=8,
            fg_color=theme["secondary_btn"],
            hover_color=theme["secondary_btn_hover"],
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=self._paste_from_clipboard,
        )
        self.paste_btn.pack(side="right")

        # Kart 2: Format, Kayıt Klasörü ve Yeni Klasör Oluşturma
        self.options_card = ctk.CTkFrame(
            container,
            fg_color=theme["card"],
            border_color=theme["card_border"],
            border_width=1,
            corner_radius=12,
        )
        self.options_card.pack(fill="x", pady=(0, 16))

        options_inner = ctk.CTkFrame(self.options_card, fg_color="transparent")
        options_inner.pack(fill="x", padx=18, pady=16)

        format_row = ctk.CTkFrame(options_inner, fg_color="transparent")
        format_row.pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(
            format_row,
            text="Format Seçimi",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color=TEXT_PRIMARY,
            width=120,
            anchor="w",
        ).pack(side="left")

        self.format_var = ctk.StringVar(value=FORMAT_OPTIONS[0])
        self.format_menu = ctk.CTkOptionMenu(
            format_row,
            values=FORMAT_OPTIONS,
            variable=self.format_var,
            height=38,
            corner_radius=8,
            fg_color=theme["input_bg"],
            button_color=theme["secondary_btn"],
            button_hover_color=theme["secondary_btn_hover"],
            dropdown_fg_color=theme["card"],
            dropdown_hover_color=theme["secondary_btn"],
            font=ctk.CTkFont(family="Segoe UI", size=13),
            text_color=TEXT_PRIMARY,
        )
        self.format_menu.pack(side="left", fill="x", expand=True)

        folder_row = ctk.CTkFrame(options_inner, fg_color="transparent")
        folder_row.pack(fill="x")

        ctk.CTkLabel(
            folder_row,
            text="Kayıt Klasörü",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color=TEXT_PRIMARY,
            width=120,
            anchor="w",
        ).pack(side="left")

        self.folder_label = ctk.CTkLabel(
            folder_row,
            text=shorten_path(self._download_dir),
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_MUTED,
            fg_color=theme["input_bg"],
            corner_radius=8,
            height=38,
            padx=12,
            anchor="w",
        )
        self.folder_label.pack(side="left", fill="x", expand=True, padx=(0, 10))

        self.folder_btn = ctk.CTkButton(
            folder_row,
            text="Klasör Seç",
            width=110,
            height=38,
            corner_radius=8,
            fg_color=theme["secondary_btn"],
            hover_color=theme["secondary_btn_hover"],
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=self._choose_folder,
        )
        self.folder_btn.pack(side="right")

        subfolder_row = ctk.CTkFrame(options_inner, fg_color="transparent")
        subfolder_row.pack(fill="x", pady=(12, 0))

        self.create_folder_var = ctk.BooleanVar(value=False)
        self.create_folder_check = ctk.CTkCheckBox(
            subfolder_row,
            text="Klasör oluştur",
            variable=self.create_folder_var,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color=TEXT_PRIMARY,
            fg_color=theme["accent"],
            hover_color=theme["accent_hover"],
            border_color=theme["input_border"],
            width=120,
            command=self._toggle_subfolder_entry,
        )
        self.create_folder_check.pack(side="left")

        self.subfolder_entry = ctk.CTkEntry(
            subfolder_row,
            placeholder_text="Klasör adı (boş bırakılırsa otomatik ad oluşturulur)",
            height=36,
            fg_color=theme["input_disabled_bg"],
            border_color=theme["input_border"],
            border_width=1,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_MUTED,
            state="disabled",
        )
        self.subfolder_entry.pack(side="left", fill="x", expand=True)

        # Ana İndir Butonu
        self.download_btn = ctk.CTkButton(
            container,
            text="İndir",
            height=46,
            corner_radius=10,
            fg_color=theme["accent"],
            hover_color=theme["accent_hover"],
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
            command=self._start_download,
        )
        self.download_btn.pack(fill="x", pady=(0, 16))

        # Kart 3: İlerleme ve Durum
        self.progress_card = ctk.CTkFrame(
            container,
            fg_color=theme["card"],
            border_color=theme["card_border"],
            border_width=1,
            corner_radius=12,
        )
        self.progress_card.pack(fill="both", expand=True)

        progress_inner = ctk.CTkFrame(self.progress_card, fg_color="transparent")
        progress_inner.pack(fill="both", expand=True, padx=18, pady=16)

        top_info = ctk.CTkFrame(progress_inner, fg_color="transparent")
        top_info.pack(fill="x", pady=(0, 10))

        self.video_title_label = ctk.CTkLabel(
            top_info,
            text="İndirmeye hazır",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        )
        self.video_title_label.pack(side="left", fill="x", expand=True)

        self.percent_label = ctk.CTkLabel(
            top_info,
            text="%0",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="e",
        )
        self.percent_label.pack(side="right", padx=(10, 0))

        self.progress_bar = ctk.CTkProgressBar(
            progress_inner,
            height=12,
            corner_radius=6,
            fg_color=theme["input_bg"],
            progress_color=theme["progress"],
        )
        self.progress_bar.pack(fill="x", pady=(0, 10))
        self.progress_bar.set(0.0)

        self.status_label = ctk.CTkLabel(
            progress_inner,
            text=self._default_status_text(theme),
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_MUTED if self._ffmpeg_ok else COLOR_WARNING,
            anchor="w",
            wraplength=580,
            justify="left",
        )
        self.status_label.pack(fill="x", anchor="w")

    def _default_status_text(self, theme: dict) -> str:
        """FFmpeg durumuna göre varsayılan bilgi metnini döndürür."""
        if self._ffmpeg_ok:
            return theme["ready_status"]
        return "Uyarı: FFmpeg bulunamadı. MP3 dönüştürme ve birleştirme için FFmpeg kurun."

    def _save_tab_state(self, tab_name: str) -> None:
        """Aktif sekmedeki form girdilerini sekme durum sözlüğüne kaydeder."""
        self._tab_states[tab_name] = {
            "urls": self.url_entry.get(),
            "format": self.format_var.get(),
            "dir": self._download_dir,
            "create_folder": self.create_folder_var.get(),
            "folder_name": self.subfolder_entry.get(),
        }

    def _restore_tab_state(self, tab_name: str) -> None:
        """Seçilen sekmenin kayıtlı form girdilerini geri yükler."""
        state = self._tab_states[tab_name]

        self.url_entry.delete(0, tk.END)
        if state["urls"]:
            self.url_entry.insert(0, state["urls"])

        self.format_var.set(state["format"])
        self._download_dir = state["dir"]
        self.folder_label.configure(text=shorten_path(self._download_dir))

        self.create_folder_var.set(state["create_folder"])
        was_disabled = not state["create_folder"]
        self.subfolder_entry.configure(state="normal")
        self.subfolder_entry.delete(0, tk.END)
        if state["folder_name"]:
            self.subfolder_entry.insert(0, state["folder_name"])
        if was_disabled:
            self.subfolder_entry.configure(state="disabled")

    def _apply_theme(self, tab_name: str) -> None:
        """Seçilen platformun temasını ve metinlerini arayüze uygular."""
        theme = PLATFORM_THEMES[tab_name]
        self.title(theme["title"])
        self.configure(fg_color=theme["bg"])

        self.tab_switcher.configure(
            fg_color=theme["card"],
            selected_color=theme["accent"],
            selected_hover_color=theme["accent_hover"],
            unselected_color=theme["card"],
            unselected_hover_color=theme["secondary_btn"],
        )

        self.header_title_label.configure(text=theme["title"])
        self.header_subtitle_label.configure(text=theme["subtitle"])
        self.url_title_label.configure(text=theme["url_label"])
        self.url_hint_label.configure(text=theme["url_hint"])

        for card in (self.url_card, self.options_card, self.progress_card):
            card.configure(fg_color=theme["card"], border_color=theme["card_border"])

        self.url_entry.configure(
            placeholder_text=theme["placeholder"],
            fg_color=theme["input_bg"],
            border_color=theme["input_border"],
        )

        for btn in (self.paste_btn, self.folder_btn):
            btn.configure(
                fg_color=theme["secondary_btn"],
                hover_color=theme["secondary_btn_hover"],
            )

        self.format_menu.configure(
            fg_color=theme["input_bg"],
            button_color=theme["secondary_btn"],
            button_hover_color=theme["secondary_btn_hover"],
            dropdown_fg_color=theme["card"],
            dropdown_hover_color=theme["secondary_btn"],
        )
        self.folder_label.configure(fg_color=theme["input_bg"])

        self.create_folder_check.configure(
            fg_color=theme["accent"],
            hover_color=theme["accent_hover"],
            border_color=theme["input_border"],
        )
        sub_enabled = self.create_folder_var.get()
        self.subfolder_entry.configure(
            placeholder_text=theme["folder_placeholder"],
            fg_color=theme["input_bg"] if sub_enabled else theme["input_disabled_bg"],
            border_color=theme["input_border"],
            text_color=TEXT_PRIMARY if sub_enabled else TEXT_MUTED,
        )

        self.download_btn.configure(
            fg_color=theme["accent"],
            hover_color=theme["accent_hover"],
        )
        self.progress_bar.configure(
            fg_color=theme["input_bg"],
            progress_color=theme["progress"],
        )

        if not self._is_downloading:
            self.progress_bar.set(0.0)
            self.percent_label.configure(text="%0")
            self.video_title_label.configure(text="İndirmeye hazır")
            self._set_status(
                self._default_status_text(theme),
                TEXT_MUTED if self._ffmpeg_ok else COLOR_WARNING,
            )

    def _on_tab_change(self, selected_tab: str) -> None:
        """YouTube ve TikTok sekmeleri arasında geçiş yapar."""
        if selected_tab == self._active_tab or selected_tab not in PLATFORM_THEMES:
            return
        if self._is_downloading:
            self.tab_switcher.set(self._active_tab)
            return

        self._save_tab_state(self._active_tab)
        self._active_tab = selected_tab
        self._restore_tab_state(selected_tab)
        self._apply_theme(selected_tab)

    def _paste_from_clipboard(self) -> None:
        """Panodaki bağlantıyı giriş kutusuna yapıştırır (sonu virgüllüyse ekler)."""
        try:
            text = self.clipboard_get().strip()
        except tk.TclError:
            self._set_status("Panoda yapıştırılacak metin bulunamadı.", COLOR_WARNING)
            return

        if not text:
            self._set_status("Pano boş.", COLOR_WARNING)
            return

        current = self.url_entry.get().rstrip()
        if current.endswith(","):
            new_value = f"{current} {text}"
            self.url_entry.delete(0, tk.END)
            self.url_entry.insert(0, new_value)
            self._set_status("Yeni bağlantı listenin sonuna eklendi.", TEXT_MUTED)
        else:
            self.url_entry.delete(0, tk.END)
            self.url_entry.insert(0, text)
            self._set_status("Bağlantı yapıştırıldı.", TEXT_MUTED)

    def _toggle_subfolder_entry(self) -> None:
        """Klasör oluştur seçeneğine göre klasör adı kutusunu etkinleştirir/devre dışı bırakır."""
        theme = PLATFORM_THEMES[self._active_tab]
        enabled = self.create_folder_var.get()
        if enabled:
            self.subfolder_entry.configure(
                state="normal",
                fg_color=theme["input_bg"],
                text_color=TEXT_PRIMARY,
            )
            self.subfolder_entry.focus_set()
        else:
            self.subfolder_entry.configure(
                state="disabled",
                fg_color=theme["input_disabled_bg"],
                text_color=TEXT_MUTED,
            )

    def _choose_folder(self) -> None:
        """Kullanıcının indirme klasörü seçmesini sağlar."""
        selected = filedialog.askdirectory(
            initialdir=str(self._download_dir),
            title="İndirilenler Klasörünü Seçin",
        )
        if selected:
            self._download_dir = Path(selected)
            self.folder_label.configure(text=shorten_path(self._download_dir))
            self._set_status(f"Kayıt klasörü güncellendi: {self._download_dir}", TEXT_MUTED)

    def _set_controls_enabled(self, enabled: bool) -> None:
        """İndirme sırasında arayüz kontrollerini kilitler veya açar."""
        state = "normal" if enabled else "disabled"
        self.tab_switcher.configure(state=state)
        self.url_entry.configure(state=state)
        self.paste_btn.configure(state=state)
        self.format_menu.configure(state=state)
        self.folder_btn.configure(state=state)
        self.create_folder_check.configure(state=state)
        if enabled and self.create_folder_var.get():
            self.subfolder_entry.configure(state="normal")
        else:
            self.subfolder_entry.configure(state="disabled")
        self.download_btn.configure(
            state=state,
            text="İndir" if enabled else "İndiriliyor...",
        )

    def _set_status(self, message: str, color: str = TEXT_MUTED) -> None:
        """Durum etiketini günceller."""
        if not self._closing:
            self.status_label.configure(text=message, text_color=color)

    def _start_download(self) -> None:
        """Girdileri doğrular ve arka plan iş parçacığında indirmeyi başlatır."""
        if self._is_downloading:
            return

        platform_key = PLATFORM_THEMES[self._active_tab]["key"]
        raw_url = self.url_entry.get()
        try:
            urls = parse_media_urls(raw_url, platform=platform_key)
        except DownloaderError as exc:
            self._set_status(str(exc), COLOR_ERROR)
            messagebox.showerror("Geçersiz Bağlantı", str(exc))
            return

        format_choice = self.format_var.get()
        base_dir = self._download_dir
        create_subfolder = self.create_folder_var.get()
        folder_name = self.subfolder_entry.get()

        self._is_downloading = True
        self._set_controls_enabled(False)
        self.progress_bar.set(0.0)
        self.percent_label.configure(text="%0")
        if platform_key == "playlist":
            initial_title = "Oynatma listesi taranıyor..."
        elif len(urls) == 1:
            initial_title = "Bağlanılıyor..."
        else:
            initial_title = f"{len(urls)} video hazırlanıyor..."
        self.video_title_label.configure(text=initial_title)
        self._set_status("İndirme başlatılıyor...", TEXT_MUTED)

        worker = threading.Thread(
            target=self._download_worker,
            args=(urls, format_choice, base_dir, create_subfolder, folder_name, platform_key),
            daemon=True,
        )
        worker.start()

    def _download_worker(
        self,
        urls: list[str],
        format_choice: str,
        base_dir: Path,
        create_subfolder: bool,
        folder_name: str,
        platform: str,
    ) -> None:
        """yt-dlp indirme işlemini arayüzü dondurmadan arka planda yürütür."""

        def on_progress(update: ProgressUpdate) -> None:
            if not self._closing:
                self.after(0, lambda u=update: self._apply_progress(u))

        def on_status(msg: str) -> None:
            if not self._closing:
                self.after(0, lambda m=msg: self._set_status(m, TEXT_MUTED))

        def on_title(title: str) -> None:
            short_title = title if len(title) <= 56 else f"{title[:53]}..."
            if not self._closing:
                self.after(0, lambda t=short_title: self.video_title_label.configure(text=t))

        try:
            if platform == "playlist":
                result = download_playlist(
                    playlist_urls=urls,
                    format_choice=format_choice,
                    base_dir=base_dir,
                    create_subfolder=create_subfolder,
                    folder_name=folder_name,
                    on_progress=on_progress,
                    on_status=on_status,
                    on_title=on_title,
                )
            else:
                result = download_batch(
                    urls=urls,
                    format_choice=format_choice,
                    base_dir=base_dir,
                    create_subfolder=create_subfolder,
                    folder_name=folder_name,
                    on_progress=on_progress,
                    on_status=on_status,
                    on_title=on_title,
                    platform=platform,
                )
            if not self._closing:
                self.after(0, lambda r=result: self._on_download_success(r))
        except DownloaderError as exc:
            if not self._closing:
                self.after(0, lambda m=str(exc): self._on_download_error(m))
        except Exception as exc:
            if not self._closing:
                self.after(
                    0,
                    lambda m=f"Beklenmeyen bir hata oluştu:\n{exc}": self._on_download_error(m),
                )

    def _apply_progress(self, update: ProgressUpdate) -> None:
        """İlerleme çubuğu ve yüzde bilgisini ana iş parçacığında günceller."""
        self.progress_bar.set(update.fraction)
        self.percent_label.configure(text=update.percent_text)
        self._set_status(update.detail_text, TEXT_MUTED)

    def _on_download_success(self, result: BatchResult) -> None:
        """İndirme başarıyla tamamlandığında arayüzü günceller."""
        self._is_downloading = False
        self._set_controls_enabled(True)
        self.progress_bar.set(1.0)
        self.percent_label.configure(text="%100")

        total = len(result.succeeded) + len(result.failed)
        if result.failed:
            summary_lines = "\n".join(
                f"- {url}: {err.splitlines()[0]}" for url, err in result.failed[:5]
            )
            self._set_status(
                f"Kısmen tamamlandı: {len(result.succeeded)}/{total} video indirildi.",
                COLOR_WARNING,
            )
            messagebox.showwarning(
                "Kısmi Tamamlanma",
                f"{len(result.succeeded)} video indirildi, {len(result.failed)} video indirilemedi.\n\n"
                f"Klasör: {result.target_dir}\n\nBaşarısız olanlar:\n{summary_lines}",
            )
            return

        if len(result.succeeded) == 1:
            title = result.succeeded[0]
            self._set_status(
                f"İndirme tamamlandı! '{title}' seçilen klasöre kaydedildi.",
                COLOR_SUCCESS,
            )
            messagebox.showinfo(
                "İndirme Tamamlandı",
                f"'{title}' başarıyla indirildi.\n\nKlasör: {result.target_dir}",
            )
            return

        self._set_status(
            f"{len(result.succeeded)} video başarıyla indirildi! Klasör: {result.target_dir}",
            COLOR_SUCCESS,
        )
        preview = "\n".join(f"• {t}" for t in result.succeeded[:8])
        if len(result.succeeded) > 8:
            preview += f"\n... ve {len(result.succeeded) - 8} video daha"
        messagebox.showinfo(
            "Toplu İndirme Tamamlandı",
            f"{len(result.succeeded)} video başarıyla indirildi.\n\n"
            f"Klasör: {result.target_dir}\n\nİndirilenler:\n{preview}",
        )

    def _on_download_error(self, message: str) -> None:
        """İndirme hatası oluştuğunda kullanıcıya anlaşılır bilgi verir."""
        self._is_downloading = False
        self._set_controls_enabled(True)
        self.progress_bar.set(0.0)
        self.percent_label.configure(text="%0")
        self.video_title_label.configure(text="İndirme başarısız")
        first_line = message.splitlines()[0]
        self._set_status(first_line, COLOR_ERROR)
        messagebox.showerror("İndirme Hatası", message)

    def _on_close(self) -> None:
        """Pencere kapatılırken güvenli çıkış yapar."""
        self._closing = True
        self.destroy()


def main() -> None:
    """Uygulama giriş noktası."""
    if "--smoke-test" in sys.argv:
        app = YouTubeDownloaderApp()
        app.update()
        for tab_name in ("TikTok", "Oynatma Listesi", "YouTube"):
            app.tab_switcher.set(tab_name)
            app._on_tab_change(tab_name)
            app.update()
        app.after(400, app._on_close)
        app.mainloop()
        print("GUI smoke test passed.")
        return

    app = YouTubeDownloaderApp()
    app.mainloop()


if __name__ == "__main__":
    main()
