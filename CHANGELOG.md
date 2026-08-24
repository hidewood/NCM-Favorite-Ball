# Changelog

## 1.2.22

- Rebuilt the popup edge as a transparent native window with an opaque rounded inner surface, preserving antialiased corners without making the panel content transparent.
- Disabled the rectangular Windows drop shadow attached to `Qt.Popup`, removing straight corner and edge remnants over browsers and other light backgrounds.
- Removed the temporary binary `QRegion` mask approach, which produced visibly stepped, non-antialiased corners.
- Added a popup-window regression test; the complete suite now contains 57 passing tests.
- Expanded the README with the v1.2.22 rounded-window behavior and current test count.

## 1.2.21

- Added a visible palette button beside the overflow menu with three persistent themes: Light, Dark, and Lake.
- Added circular color swatches and a selected-ring state to the theme menu.
- Added the Lake palette from the provided reference: pale blue-gray surfaces, lake-blue accents, deep blue text, and low-saturation controls.
- Theme changes rebuild and reopen the popup immediately while preserving the current controller, track, playlists, and user data.
- Kept error states semantically red in the Lake theme instead of conflating them with the blue accent color.
- Preserved a hash-verified `1.2.20` source backup for rollback.

## 1.2.20

- Rebuilt the floating panel around Apple Music's compact MiniPlayer hierarchy instead of applying Apple-like colors to the previous utility-card layout.
- Made artwork and track metadata the primary surface, centered the borderless transport controls, and changed progress and volume tracks to neutral semantic colors.
- Moved original-cover download and cover retry into an icon-only overflow menu.
- Replaced playlist cards with a continuous separator list and changed new-playlist creation to an icon control.
- Added system light/dark semantic palettes and explicit Chinese UI typography with readable vector controls in both appearances.
- Reduced the responsive popup footprint and verified the layout at `500x660` and `420x500` without footer or control overlap.
- Preserved a hash-verified `1.2.19` source backup for immediate rollback.

## 1.2.19

- Refined the floating panel with a restrained Apple-inspired visual system while preserving the NetEase red accent and all existing workflows.
- Added elided long-track metadata, a click-to-seek timeline with hover time previews, a vector mute button, and a visible volume percentage.
- Added distinct loading, unavailable, retryable error, collection-in-progress, success, and failure states.
- Improved playlist search, scrolling, compact-screen sizing, and popup placement so content remains usable on smaller displays.
- Unified the create-playlist and QR login dialogs with the updated typography, spacing, controls, and corner radii.

## 1.2.18

- Fixed the play/pause icon state by using CloudMusic's actual player enum (`Pause=1`, `Playing=2`).

## 1.2.17

- Added a live playback timeline with elapsed and total time to the floating panel.
- Added a debounced slider for CloudMusic's internal volume without changing Windows system volume.
- Progress seeking and volume changes are guarded by the exact current song ID so a late action cannot affect a newly selected track.
- The play/pause button now reflects CloudMusic's real playback state.
- Player controls dynamically discover the current client actions and disable themselves when precise recognition or compatible client controls are unavailable.

## 1.2.16

- Automatically sanitizes historical API logs, rotates `api.log` at 5 MB, and retains two backups.
- Automatically removes unused `_original_v5` cover caches and caps v6 caches at 160 files or 128 MB, oldest first.
- Exact song-ID validation failures now abort collection instead of falling back to a guessed search result.
- Search-based collection requires an exact normalized title, complete artist combination, and known album.
- Current-song workers use sequence IDs so late results cannot overwrite a newer track.
- The local Node sidecar now has a validated PID/fingerprint record and upgrades legacy or outdated project-owned processes.
- Release builds package the reviewed local API source and include all required WinRT hidden imports.
- Config and encrypted Cookie writes are now atomic.

## 1.2.15

- Automatically restarts an ordinarily launched NetEase client once per process lifetime to restore exact CDP song metadata; this can be disabled from the floating-ball menu.
- Background cover prefetch now uses the same precise current-track source as the popup.
- Clears the previous song's artwork immediately and keeps the placeholder when the new cover cannot be identified reliably.
- Accepts equivalent NetEase CDN host aliases and harmless artist separator / `feat.` variants without weakening release matching.
- Reuses exact song-ID caches when song detail is temporarily unavailable and rejects invalid image responses before caching.
- Distinguishes ambiguous, search, download, redirect, and invalid-image cover failures for diagnostics.
- Prevents helper processes such as `cloudmusic_reporter.exe` from being mistaken for the player.
- Redacts login Cookie query values from the bundled local API success log.

## 1.2.14

- Added creation of normal NetEase playlists from the floating-ball playlist picker.
- New playlists support an optional description and custom cover image.
- Selected cover images are EXIF-corrected, center-cropped to a square, previewed, and uploaded as JPEG.
- When no image is selected, no cover override is sent, preserving NetEase's native automatic-cover behavior.
- Partial metadata failures are reported while preserving a playlist that was already created successfully.

## 1.2.13

- Added direct artwork reading from NetEase's Windows media session.
- Window-title metadata is now enriched only by a matching NetEase session, including album and thumbnail data.
- Unrelated Windows media sessions are never used for artwork or current-track recognition.
- Added the missing WinRT collections and storage-stream dependencies required by media-session enumeration and thumbnail reads.
- Strict NetEase API matching remains the fallback when the client does not expose a thumbnail.

## 1.2.12

- Fixed incorrect artwork for songs with the same title and artists across multiple releases.
- Artwork lookup now prefers the client URL, then an exact NetEase song ID, then a strict search fallback.
- Ambiguous search results with different artwork now show the placeholder instead of guessing.
- Cover caches now use exact song IDs or normalized source URLs and the `_original_v6` generation.
- Old `_original_v5` caches are preserved but no longer read.
- Cover URLs are restricted to trusted NetEase Music image hosts.
- Cover downloads use the same strict resolution policy and reject ambiguous artwork.


## 1.2.11

- Fixed cover download error `name 'Path' is not defined`.
- Added the missing `Path` import in `cover_service.py`.
- No changes to the cover-download workflow, popup behavior, playlists, favorites, startup, or media controls.


## 1.2.10

- Fixed the popup disappearing when `下载封面` was clicked.
- Root cause: PlaylistPopup uses `Qt.Popup`; opening a native Save As dialog closes it when focus moves away.
- Removed the native QFileDialog from the cover-download workflow.
- One click now saves the untouched original artwork directly to `data/downloaded_covers/`.
- Existing files are never silently overwritten; `(2)`, `(3)`, etc. are appended when needed.
- Worker performs only network + file I/O; popup updates use queued Qt connections.
- `重新读取` remains removed; original-cover full display is unchanged.


## 1.2.9

- Reworked cover download to eliminate the crash after `正在获取原始封面…`.
- The Save As dialog now opens first and always on the GUI thread.
- The background worker now performs only HTTP download + direct file write.
- No image bytes, Track objects, or QFileDialog calls cross the worker/UI boundary.
- The worker appends the actual source extension when the user leaves the filename suffix blank.
- `重新读取` remains removed.
- Original-cover full display remains unchanged.
- No changes to login, playlists, favorites, startup recovery, watcher, or media controls.


## 1.2.8

- Fixed floating-ball click not opening the popup.
- Root cause: v1.2.7 removed the visible `重新读取` button but left two stale `self.refresh_button` references in `reset_for_open()` and `set_busy()`.
- Removed both stale references.
- Download-cover GUI-thread fix from v1.2.7 is preserved.
- Original-cover display from v1.2.6 is preserved.
- No changes to login, playlists, favorites, startup recovery, watcher, or media controls.


## 1.2.7

- Fixed `下载封面` appearing to do nothing: the native save dialog is now always opened on the Qt GUI thread through explicit queued signals.
- The download button immediately changes to `下载中…` while the original artwork is fetched.
- Removed the visible `重新读取` button.
- Original-format download remains byte-for-byte; no resize or transcoding.
- v1.2.6 original-cover display behavior is preserved.
- No changes to login, playlists, favorites, startup recovery, watcher, or media controls.


## 1.2.6

- Fixed incomplete artwork at the source: the UI no longer requests NetEase `?param=640y640`, which can crop non-square artwork.
- Display covers now use the original `picUrl` bytes, the same source policy as `下载封面`.
- New `_original_v5` cache generation prevents old cropped thumbnails from being reused.
- CoverLabel draws the complete native pixmap directly with `SmoothPixmapTransform`.
- Removed the previous manual DPR pre-scale / second resampling pass.
- No changes to login, playlists, favorites, startup recovery, watcher, or media controls.


## 1.2.5

- Rebuilt directly from stable v1.2.2.
- Fixed non-square artwork cropping: full cover is shown with KeepAspectRatio.
- Raised display-cover request to 640px and moved to a new cache generation.
- Added original-format cover download with no resize/transcode.
- Preserved every stable AppController method from v1.2.2.
- No volume/progress experimental features.

## 1.2.0
- 新增上一首 / 播放暂停 / 下一首
- 新增 Windows EXE onedir 构建与 GitHub Actions
- EXE 模式支持开机 watcher
- 整理 GitHub README / 第三方说明

早期记录见 `docs/development-history.md`。
