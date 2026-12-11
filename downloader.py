"""YouTube video ve ses indirme motoru (yt-dlp sarmalayıcısı)."""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import parse_qs, urlparse

import yt_dlp

ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
INVALID_FOLDER_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


FORMAT_OPTIONS = [
    "En İyi Kalite (MP4)",
    "1080p (MP4)",
    "720p (MP4)",
    "Sadece Ses (MP3)",
]

YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}

TIKTOK_HOSTS = {
    "tiktok.com",
    "www.tiktok.com",
    "m.tiktok.com",
    "vm.tiktok.com",
    "vt.tiktok.com",
    "v.tiktok.com",
}

PLATFORM_META = {
    "youtube": {
        "label": "YouTube",
        "hosts": YOUTUBE_HOSTS,
        "domain_suffix": ".youtube.com",
        "example": "youtube.com veya youtu.be",
        "folder_prefix": "YouTube_Indirmeler",
    },
    "tiktok": {
        "label": "TikTok",
        "hosts": TIKTOK_HOSTS,
        "domain_suffix": ".tiktok.com",
        "example": "tiktok.com veya vm.tiktok.com",
        "folder_prefix": "TikTok_Indirmeler",
    },
    "playlist": {
        "label": "YouTube Oynatma Listesi",
        "hosts": YOUTUBE_HOSTS,
        "domain_suffix": ".youtube.com",
        "example": "youtube.com/playlist?list=...",
        "folder_prefix": "YouTube_Liste",
    },
}


class DownloaderError(Exception):
    """Kullanıcıya doğrudan gösterilebilecek anlaşılır indirme hatası."""


@dataclass(frozen=True)
class ProgressUpdate:
    """Arayüze gönderilecek anlık indirme ilerleme bilgisi."""

    fraction: float
    percent_text: str
    detail_text: str


@dataclass(frozen=True)
class BatchResult:
    """Toplu veya tekli indirme sonucunda dönen özet bilgi."""

    target_dir: Path
    succeeded: list[str]
    failed: list[tuple[str, str]]


def get_ffmpeg_executable() -> Optional[str]:
    """Sistemdeki veya yerleşik imageio-ffmpeg paketindeki FFmpeg yolunu döndürür."""
    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return system_ffmpeg

    try:
        import imageio_ffmpeg  # type: ignore

        bundled = imageio_ffmpeg.get_ffmpeg_exe()
        if bundled and Path(bundled).exists():
            return bundled
    except Exception:
        pass

    return None


def is_ffmpeg_available() -> bool:
    """Kullanılabilir bir FFmpeg çalıştırılabilir dosyası olup olmadığını döndürür."""
    return get_ffmpeg_executable() is not None


def get_default_download_dir() -> Path:
    """Varsayılan İndirilenler (Downloads) klasörünü döndürür."""
    downloads = Path.home() / "Downloads"
    if downloads.exists() and downloads.is_dir():
        return downloads
    return Path.home()


def validate_media_url(raw_url: str, platform: str = "youtube") -> str:
    """Girilen metnin seçilen platform için geçerli bir video bağlantısı olduğunu doğrular."""
    meta = PLATFORM_META.get(platform)
    if meta is None:
        raise DownloaderError(f"Desteklenmeyen platform: {platform}")

    label = meta["label"]
    url = raw_url.strip()
    if not url:
        raise DownloaderError(f"Lütfen bir {label} video bağlantısı girin.")

    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise DownloaderError(
            "Geçersiz bağlantı formatı. Bağlantı 'https://' veya 'http://' ile başlamalıdır."
        )

    host = parsed.netloc.split(":")[0].lower()
    if host not in meta["hosts"] and not host.endswith(meta["domain_suffix"]):
        raise DownloaderError(
            f"Lütfen geçerli bir {label} bağlantısı girin (ör. {meta['example']})."
        )

    if platform == "playlist":
        list_ids = parse_qs(parsed.query).get("list") or []
        if not any(item.strip() for item in list_ids):
            raise DownloaderError(
                "Bu bağlantı bir oynatma listesi içermiyor ('list=' parametresi bulunamadı).\n"
                "Örnek: https://www.youtube.com/playlist?list=..."
            )

    return url


def validate_youtube_url(raw_url: str) -> str:
    """Girilen metnin geçerli bir YouTube bağlantısı olduğunu doğrular."""
    return validate_media_url(raw_url, platform="youtube")


def parse_media_urls(raw_input: str, platform: str = "youtube") -> list[str]:
    """Virgülle ayrılmış bir veya birden fazla bağlantıyı platforma göre ayrıştırır ve doğrular."""
    meta = PLATFORM_META.get(platform)
    label = meta["label"] if meta else "video"

    parts = [part.strip() for part in raw_input.replace("\n", ",").replace("\r", ",").split(",")]
    candidates = [part for part in parts if part]
    if not candidates:
        raise DownloaderError(f"Lütfen en az bir {label} video bağlantısı girin.")

    validated: list[str] = []
    for idx, candidate in enumerate(candidates, start=1):
        try:
            validated.append(validate_media_url(candidate, platform=platform))
        except DownloaderError as exc:
            if len(candidates) > 1:
                raise DownloaderError(f"{idx}. bağlantı geçersiz: {exc}") from exc
            raise

    # Aynı bağlantının yanlışlıkla iki kez indirilmesini önle (sırayı koruyarak).
    return list(dict.fromkeys(validated))


def parse_youtube_urls(raw_input: str) -> list[str]:
    """Virgülle ayrılmış bir veya birden fazla YouTube bağlantısını ayrıştırır ve doğrular."""
    return parse_media_urls(raw_input, platform="youtube")


def sanitize_folder_name(name: str) -> str:
    """Windows dosya/klasör adlarında geçersiz karakterleri temizler."""
    cleaned = INVALID_FOLDER_CHARS_RE.sub("_", name.strip())
    return cleaned.strip(" .")


def prepare_target_directory(
    base_dir: Path,
    create_subfolder: bool,
    folder_name: str = "",
    platform: str = "youtube",
) -> Path:
    """İndirilecek dosyalar için hedef klasörü doğrular ve gerekirse yeni alt klasör oluşturur."""
    if not base_dir.exists() or not base_dir.is_dir():
        raise DownloaderError("Seçilen kayıt klasörü bulunamadı. Lütfen geçerli bir klasör seçin.")

    if not create_subfolder:
        return base_dir

    prefix = PLATFORM_META.get(platform, {}).get("folder_prefix", "Indirmeler")
    clean_name = sanitize_folder_name(folder_name)
    if not clean_name:
        clean_name = f"{prefix}_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}"

    target_dir = base_dir / clean_name
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise DownloaderError(
            f"Yeni klasör oluşturulamadı ({clean_name}):\n{exc}"
        ) from exc

    return target_dir


def format_bytes(num_bytes: Optional[float]) -> str:
    """Bayt değerini okunabilir boyut metnine çevirir."""
    if not num_bytes or num_bytes <= 0:
        return "0 B"
    units = ["B", "KB", "MB", "GB"]
    value = float(num_bytes)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} GB"


def format_eta(seconds: Optional[float]) -> str:
    """Kalan süreyi ss:dd veya dd:sn biçimine çevirir."""
    if seconds is None or seconds < 0:
        return "--:--"
    total = int(seconds)
    mins, secs = divmod(total, 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def build_ydl_options(
    format_choice: str,
    output_dir: Path,
    progress_hook: Callable[[dict], None],
    postprocessor_hook: Callable[[dict], None],
) -> dict:
    """Seçilen formata göre yt-dlp yapılandırma sözlüğünü oluşturur."""
    ffmpeg_exe = get_ffmpeg_executable() if is_ffmpeg_available() else None
    ffmpeg_ready = ffmpeg_exe is not None

    if format_choice == "Sadece Ses (MP3)" and not ffmpeg_ready:
        raise DownloaderError(
            "MP3 dönüştürme işlemi için FFmpeg gereklidir.\n\n"
            "Çözüm: 'pip install imageio-ffmpeg' veya 'winget install Gyan.FFmpeg' "
            "komutunu çalıştırıp uygulamayı yeniden başlatın."
        )

    base_opts: dict = {
        "outtmpl": str(output_dir / "%(title).120B.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "nocolor": True,
        "color": {"stderr": "never", "stdout": "never"},
        "retries": 3,
        "fragment_retries": 3,
        "socket_timeout": 20,
        "progress_hooks": [progress_hook],
        "postprocessor_hooks": [postprocessor_hook],
    }
    if ffmpeg_exe:
        base_opts["ffmpeg_location"] = ffmpeg_exe

    if format_choice == "Sadece Ses (MP3)":
        base_opts.update(
            {
                "format": "bestaudio/best",
                "postprocessors": [
                    {
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": "mp3",
                        "preferredquality": "192",
                    }
                ],
            }
        )
        return base_opts

    if not ffmpeg_ready:
        # FFmpeg olmadan yalnızca birleştirme gerektirmeyen tek akışlı MP4 indirilebilir.
        if format_choice == "1080p (MP4)":
            fmt = "best[height<=1080][ext=mp4]/best[ext=mp4]/best"
        elif format_choice == "720p (MP4)":
            fmt = "best[height<=720][ext=mp4]/best[ext=mp4]/best"
        else:
            fmt = "best[ext=mp4]/best"
        base_opts["format"] = fmt
        return base_opts

    if format_choice == "1080p (MP4)":
        fmt = "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best[ext=mp4]/best"
    elif format_choice == "720p (MP4)":
        fmt = "bestvideo[height<=720]+bestaudio/best[height<=720]/best[ext=mp4]/best"
    else:
        fmt = "bestvideo+bestaudio/best[ext=mp4]/best"

    base_opts.update(
        {
            "format": fmt,
            "format_sort": ["res", "ext:mp4:m4a"],
            "merge_output_format": "mp4",
        }
    )
    return base_opts


def translate_error(exc: Exception) -> str:
    """Teknik yt-dlp ve ağ istisnalarını anlaşılır Türkçe hata mesajlarına çevirir."""
    if isinstance(exc, DownloaderError):
        return str(exc)

    msg = ANSI_ESCAPE_RE.sub("", str(exc)).strip()
    lower = msg.lower()

    if "ffmpeg" in lower or "ffprobe" in lower or "merging of multiple formats" in lower:
        return (
            "FFmpeg hatası oluştu. Yüksek kaliteli video birleştirme veya MP3 "
            "dönüştürme işlemleri için FFmpeg gereklidir.\n\n"
            "Kurulum için: pip install imageio-ffmpeg"
        )

    if "format is not available" in lower:
        if not is_ffmpeg_available():
            return (
                "Bu video için tek parça (birleştirme gerektirmeyen) format bulunamadı.\n\n"
                "YouTube bu videoda video ve sesi ayrı akışlar halinde sunuyor; "
                "indirebilmek için FFmpeg gereklidir (pip install imageio-ffmpeg)."
            )
        return (
            "Seçilen kalite/format bu video için mevcut değil. "
            "Lütfen 'En İyi Kalite (MP4)' seçeneğini deneyin."
        )

    if any(
        token in lower
        for token in (
            "urlopen error",
            "connection",
            "timed out",
            "timeout",
            "getaddrinfo failed",
            "nameresolutionerror",
            "network is unreachable",
            "temporary failure in name resolution",
            "unable to download",
            "http error 429",
            "http error 5",
        )
    ):
        return (
            "İnternet bağlantısı hatası veya sunucuya erişilemiyor. "
            "Lütfen bağlantınızı kontrol edip tekrar deneyin."
        )

    if any(
        token in lower
        for token in (
            "is not a valid url",
            "unsupported url",
            "video unavailable",
            "this video is unavailable",
            "private video",
            "sign in to confirm",
            "incomplete youtube id",
        )
    ):
        return (
            "Video bulunamadı veya indirilemiyor. Bağlantının doğru, videonun "
            "herkese açık ve erişilebilir olduğundan emin olun."
        )

    if isinstance(exc, PermissionError) or "permission denied" in lower or "errno 13" in lower:
        return "Seçili klasöre yazma izni yok. Lütfen başka bir kayıt klasörü seçin."

    if "no space left" in lower:
        return "Diskte yeterli boş alan kalmadı."

    return f"İndirme sırasında bir hata oluştu:\n{msg}"


def download_media(
    url: str,
    format_choice: str,
    output_dir: Path,
    on_progress: Callable[[ProgressUpdate], None],
    on_status: Callable[[str], None],
    on_title: Callable[[str], None],
    platform: str = "youtube",
) -> str:
    """Verilen platform bağlantısını seçilen formatta indirir ve dosya adını döndürür."""
    clean_url = validate_media_url(url, platform=platform)

    if not output_dir.exists() or not output_dir.is_dir():
        raise DownloaderError("Seçilen kayıt klasörü bulunamadı. Lütfen geçerli bir klasör seçin.")

    downloaded_title = ""

    def progress_hook(data: dict) -> None:
        nonlocal downloaded_title
        info = data.get("info_dict") or {}
        title = info.get("title")
        if title and title != downloaded_title:
            downloaded_title = title
            on_title(title)

        status = data.get("status")
        if status == "downloading":
            downloaded = data.get("downloaded_bytes") or 0
            total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
            if total > 0:
                fraction = max(0.0, min(1.0, downloaded / total))
            else:
                fraction = 0.0

            percent_val = fraction * 100
            speed = data.get("speed")
            eta = data.get("eta")
            speed_str = f"{format_bytes(speed)}/s" if speed else "-- KB/s"
            eta_str = format_eta(eta)
            size_str = (
                f"{format_bytes(downloaded)} / {format_bytes(total)}"
                if total > 0
                else format_bytes(downloaded)
            )
            on_progress(
                ProgressUpdate(
                    fraction=fraction,
                    percent_text=f"%{percent_val:.1f}",
                    detail_text=f"İndiriliyor ({size_str}) • {speed_str} • Kalan: {eta_str}",
                )
            )
        elif status == "finished":
            on_progress(
                ProgressUpdate(
                    fraction=0.95,
                    percent_text="%95",
                    detail_text="Dosya indirildi, son işlemler uygulanıyor...",
                )
            )

    def postprocessor_hook(data: dict) -> None:
        status = data.get("status")
        if status == "started":
            on_status("Ses/video işleniyor (FFmpeg)...")
        elif status == "finished":
            on_progress(
                ProgressUpdate(
                    fraction=1.0,
                    percent_text="%100",
                    detail_text="İşleme tamamlandı!",
                )
            )

    ydl_opts = build_ydl_options(
        format_choice=format_choice,
        output_dir=output_dir,
        progress_hook=progress_hook,
        postprocessor_hook=postprocessor_hook,
    )

    try:
        on_status("Video bilgileri alınıyor...")
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(clean_url, download=True)
            title = (info or {}).get("title") or downloaded_title or "Video"
            on_title(title)
            return title
    except Exception as exc:
        raise DownloaderError(translate_error(exc)) from exc


def download_batch(
    urls: list[str],
    format_choice: str,
    base_dir: Path,
    create_subfolder: bool,
    folder_name: str,
    on_progress: Callable[[ProgressUpdate], None],
    on_status: Callable[[str], None],
    on_title: Callable[[str], None],
    platform: str = "youtube",
) -> BatchResult:
    """Bir veya birden fazla video bağlantısını (isteğe bağlı yeni klasöre) indirir."""
    if not urls:
        raise DownloaderError("Lütfen en az bir video bağlantısı girin.")

    target_dir = prepare_target_directory(
        base_dir=base_dir,
        create_subfolder=create_subfolder,
        folder_name=folder_name,
        platform=platform,
    )

    total = len(urls)
    succeeded: list[str] = []
    failed: list[tuple[str, str]] = []

    for idx, url in enumerate(urls):
        prefix = f"[{idx + 1}/{total}] " if total > 1 else ""
        if total > 1:
            on_title(f"{prefix}Hazırlanıyor...")

        def item_progress(update: ProgressUpdate, i: int = idx, pfx: str = prefix) -> None:
            if total == 1:
                on_progress(update)
                return
            overall = max(0.0, min(1.0, (i + update.fraction) / total))
            on_progress(
                ProgressUpdate(
                    fraction=overall,
                    percent_text=f"%{overall * 100:.0f} ({i + 1}/{total})",
                    detail_text=f"{pfx}{update.detail_text}",
                )
            )

        def item_status(msg: str, pfx: str = prefix) -> None:
            on_status(f"{pfx}{msg}")

        def item_title(title: str, pfx: str = prefix) -> None:
            on_title(f"{pfx}{title}")

        try:
            title = download_media(
                url=url,
                format_choice=format_choice,
                output_dir=target_dir,
                on_progress=item_progress,
                on_status=item_status,
                on_title=item_title,
                platform=platform,
            )
            succeeded.append(title)
        except DownloaderError as exc:
            if total == 1:
                raise
            failed.append((url, str(exc)))

    if total > 1 and not succeeded and failed:
        first_err = failed[0][1]
        raise DownloaderError(
            f"Hiçbir video indirilemedi ({len(failed)}/{total} hata).\n\nİlk hata:\n{first_err}"
        )

    return BatchResult(target_dir=target_dir, succeeded=succeeded, failed=failed)


def extract_playlist_videos(playlist_url: str) -> tuple[str, list[str]]:
    """Bir YouTube oynatma listesinin başlığını ve video URL listesini çıkarır."""
    clean_url = validate_media_url(playlist_url, platform="playlist")
    ydl_opts: dict = {
        "extract_flat": "in_playlist",
        "noplaylist": False,
        "quiet": True,
        "no_warnings": True,
        "nocolor": True,
        "color": {"stderr": "never", "stdout": "never"},
        "ignoreerrors": True,
        "socket_timeout": 20,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(clean_url, download=False)
    except Exception as exc:
        raise DownloaderError(translate_error(exc)) from exc

    if not info:
        raise DownloaderError(
            "Oynatma listesi bilgileri alınamadı. Listenin gizli olmadığından emin olun."
        )

    playlist_title = (info.get("title") or "").strip()
    raw_entries = info.get("entries") or []
    video_urls: list[str] = []
    for entry in raw_entries:
        if not entry:
            continue
        entry_url = (entry.get("url") or "").strip()
        entry_id = (entry.get("id") or "").strip()
        if entry_url.startswith("http"):
            video_urls.append(entry_url)
        elif entry_id:
            video_urls.append(f"https://www.youtube.com/watch?v={entry_id}")

    unique_urls = list(dict.fromkeys(video_urls))
    if not unique_urls:
        raise DownloaderError(
            "Oynatma listesinde indirilebilir video bulunamadı veya liste gizli."
        )

    return playlist_title, unique_urls


def download_playlist(
    playlist_urls: list[str],
    format_choice: str,
    base_dir: Path,
    create_subfolder: bool,
    folder_name: str,
    on_progress: Callable[[ProgressUpdate], None],
    on_status: Callable[[str], None],
    on_title: Callable[[str], None],
) -> BatchResult:
    """Bir veya birden fazla YouTube oynatma listesindeki tüm videoları indirir."""
    if not playlist_urls:
        raise DownloaderError("Lütfen bir YouTube oynatma listesi bağlantısı girin.")

    if format_choice == "Sadece Ses (MP3)" and not is_ffmpeg_available():
        raise DownloaderError(
            "MP3 dönüştürme işlemi için FFmpeg gereklidir.\n\n"
            "Çözüm: 'pip install imageio-ffmpeg' veya 'winget install Gyan.FFmpeg' "
            "komutunu çalıştırıp uygulamayı yeniden başlatın."
        )

    if not base_dir.exists() or not base_dir.is_dir():
        raise DownloaderError("Seçilen kayıt klasörü bulunamadı. Lütfen geçerli bir klasör seçin.")

    all_videos: list[str] = []
    first_playlist_title = ""
    for idx, pl_url in enumerate(playlist_urls, start=1):
        prefix = f"[{idx}/{len(playlist_urls)}] " if len(playlist_urls) > 1 else ""
        on_status(f"{prefix}Oynatma listesi taranıyor...")
        pl_title, videos = extract_playlist_videos(pl_url)
        if not first_playlist_title and pl_title:
            first_playlist_title = pl_title
        all_videos.extend(videos)

    unique_videos = list(dict.fromkeys(all_videos))
    effective_folder_name = folder_name.strip()
    if create_subfolder and not effective_folder_name and len(playlist_urls) == 1 and first_playlist_title:
        effective_folder_name = first_playlist_title

    on_status(f"Toplam {len(unique_videos)} video bulundu, indirme başlıyor...")
    return download_batch(
        urls=unique_videos,
        format_choice=format_choice,
        base_dir=base_dir,
        create_subfolder=create_subfolder,
        folder_name=effective_folder_name,
        on_progress=on_progress,
        on_status=on_status,
        on_title=on_title,
        platform="youtube",
    )
