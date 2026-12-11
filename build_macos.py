"""Build an unsigned .app with a shared robust launcher and Finder icon."""
from pathlib import Path
import shutil,plistlib
from version import VERSION
ROOT=Path(__file__).parent
app=ROOT/'build'/'MediathekAtlas.app'
if app.exists():shutil.rmtree(app)
resources=app/'Contents'/'Resources';code=resources/'app';macos=app/'Contents'/'MacOS'
code.mkdir(parents=True);macos.mkdir(parents=True)
for name in ('core.py','storage_locations.py','watch_home.py','kids_catalog.py','local_titles.py','lokal.py','lokal_enrichment.py','lokal_details.py','lokal_tracks.py','lokal_purge.py','lokal_tidy.py','nfo_streams.py','ratings.py','film_collections.py','genre_sources.py','fernsehserien.py','netshares.py','sender_images.py','site_pictures.py','kids_rules.py','kids_profiles.py','kids_lock.py','fs_browse.py','languages.py','tracks.py','planner.py','provider_base.py','routing.py','api_keys.py','samsung_tvplus.py','crunchyroll.py','crunchyroll_enrichment.py','plex.py','plex_downloads.py','plex_enrichment.py','servustv.py','servustv_enrichment.py','servustv_downloads.py','dmax.py','dmax_enrichment.py','filmfriend.py','filmfriend_enrichment.py','dailyme.py','dailyme_enrichment.py','redbulltv.py','redbulltv_enrichment.py','redbulltv_downloads.py','sender_live.py','epg.py','rtlplus.py','rtlplus_enrichment.py','range_relay.py','cast_photos.py','people.py','download_nfo.py','watch_state.py','storage_policy.py','encoder.py','archive_receipts.py','ed25519_lite.py','light_theme.py','system_monitor.py','archive_recognition.py','archive_probe_queue.py','archive_selection.py','archive_scan_recovery.py','archive_transfer.py','archive_extras.py','archive_uploaders.py','platform_registry.py','categories.py','task_control.py','ui_prefs.py','unified_index.py','portal_snapshot.py','stable_runtime.py','imdb_archive.py','matching.py','title_norm.py','artwork.py','downloads.py','runtime_tools.py','metadata.py','local_library.py','negative_cache.py','provider_stats.py','tvdb.py','series_download.py','series_autoload.py','subscriptions.py','diagnostics.py','diagnostic_extensions.py','diagnostics_cli.py','catalog.py','catalog_service.py','meshjournal.py','streaming.py','meshpeer.py','filmlist.py','broadcaster.py','video_causality.py','netzkino.py','netzkino_details.py','yt_dlp_probe.py','netzkino_enrichment.py','netzkino_downloads.py','ytdl_bridge.py','pluto.py','pluto_downloads.py','pluto_enrichment.py','portal_reference.py','portal_enrichment.py','hls_guard.py','hls_variants.py','download_quality.py','page_scripts.py','http_timing.py','netcheck.py','reference_share.py','portal_title.py','job_queue.py','download_retry.py','justwatch.py','justwatch_downloads.py','justwatch_enrichment.py','rakuten.py','rakuten_downloads.py','rakuten_enrichment.py','youtube.py','youtube_downloads.py','youtube_enrichment.py','youtube_store.py','youtube_abos.py','youtube_discover.py','live_tv.py','db_backup.py','archive_downloads.py','video_backfill.py','portal_sources.py','portal_control.py','portal_metadata_policy.py','joyn.py','joyn_enrichment.py','toggo.py','toggo_enrichment.py','server.py','instance.py','access.py','version.py','browser_extension.py','LICENSE'):
    shutil.copy2(ROOT/name,code/name)
for name in ('web','vendor','archive_core','assets'):
    shutil.copytree(ROOT/name,code/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
shutil.copy2(ROOT/'assets'/'MediathekAtlas.icns',resources/'MediathekAtlas.icns')
plist={'CFBundleName':'MediathekAtlas','CFBundleDisplayName':'MediathekAtlas','CFBundleIdentifier':'de.mediathekatlas.desktop','CFBundleVersion':'6401','CFBundleShortVersionString':VERSION,'CFBundleExecutable':'MediathekAtlas','CFBundleIconFile':'MediathekAtlas.icns','CFBundlePackageType':'APPL','LSUIElement':True,'LSMinimumSystemVersion':'11.0'}
(app/'Contents'/'Info.plist').write_bytes(plistlib.dumps(plist))
launcher=macos/'MediathekAtlas';shutil.copy2(ROOT/'launcher.sh',launcher);launcher.chmod(0o755)
# 0.6.269 (externe Bewertung 2.12.): das Netzkino-WebKit-Fenster (Swift) entfällt – Netzkino spielt seit 0.5.34 im
# eingebauten Player; damit entfällt auch die einzige Warnung dieses Baus. Die Modulliste oben muss der NAS-/Desktop-Liste
# entsprechen (build_nas.app_files); weicht sie ab, bricht der Bau ab statt ein unvollständiges Paket zu liefern.
import ast,sys
import build_nas
_listed={n for n in ast.literal_eval(next(x.iter for x in ast.walk(ast.parse((ROOT/'build_macos.py').read_text(encoding='utf-8')))
                                            if isinstance(x,ast.For) and isinstance(x.iter,ast.Tuple) and len(x.iter.elts)>5))}
_wanted=set(build_nas.app_files())
if _listed!=_wanted:
    sys.exit('FEHLER: macOS-Modulliste weicht ab – fehlt: %s; zu viel: %s'%(sorted(_wanted-_listed),sorted(_listed-_wanted)))
print(app)
