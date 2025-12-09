#!/usr/bin/env python3
"""
Main Flask Server - With M3U8 Streaming & Subtitle Support
"""

from flask import Flask, request, jsonify, send_file, render_template, Response
from flask_cors import CORS
import asyncio
import os
import uuid
from pathlib import Path
from threading import Thread
import time
import json
from urllib.parse import urljoin
import re
import requests

from config import *
from utils.omdb import search_content, get_details, get_trending, get_by_genre
from utils.downloader import VideoDownloader

# Get the project root directory (one level up from backend/)
BASE_DIR = Path(__file__).parent.parent

# Create Flask app with correct template and static folders
app = Flask(__name__,
            template_folder=str(BASE_DIR / 'frontend' / 'templates'),
            static_folder=str(BASE_DIR / 'frontend' / 'static'))
CORS(app)

# Create cache directories
CACHE_DIR = BASE_DIR / 'backend' / 'cache'
M3U8_CACHE_DIR = CACHE_DIR / 'm3u8'
SUBTITLE_CACHE_DIR = CACHE_DIR / 'subtitles'
METADATA_CACHE_DIR = CACHE_DIR / 'metadata'

for cache_dir in [M3U8_CACHE_DIR, SUBTITLE_CACHE_DIR, METADATA_CACHE_DIR]:
    cache_dir.mkdir(parents=True, exist_ok=True)

# Store download progress
download_progress = {}
zip_cleanup_schedule = {}

# Store streaming sessions (in-memory cache for metadata)
streaming_sessions = {}
stream_progress = {}

def log(message):
    """Log with timestamp"""
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)

# ============================================================================
# METADATA CACHING
# ============================================================================

def cache_metadata(imdb_id, metadata):
    """Cache metadata to disk and memory"""
    # Memory cache
    streaming_sessions[imdb_id] = metadata
    
    # Disk cache
    cache_file = METADATA_CACHE_DIR / f"{imdb_id}.json"
    try:
        with open(cache_file, 'w') as f:
            json.dump(metadata, f)
        log(f"Cached metadata: {metadata.get('Title')}")
    except Exception as e:
        log(f"Metadata cache error: {e}")

def get_cached_metadata(imdb_id):
    """Get cached metadata from memory or disk"""
    # Try memory first
    if imdb_id in streaming_sessions:
        return streaming_sessions[imdb_id]
    
    # Try disk
    cache_file = METADATA_CACHE_DIR / f"{imdb_id}.json"
    if cache_file.exists():
        try:
            with open(cache_file, 'r') as f:
                metadata = json.load(f)
                streaming_sessions[imdb_id] = metadata  # Load to memory
                return metadata
        except Exception as e:
            log(f"Metadata read error: {e}")
    
    return None

# ============================================================================
# M3U8 & SUBTITLE CACHING
# ============================================================================

def get_cache_key(imdb_id, season=None, episode=None):
    """Generate cache key for M3U8/subtitle"""
    if season and episode:
        return f"{imdb_id}_s{season:02d}e{episode:02d}"
    return imdb_id

def get_cached_m3u8(imdb_id, season=None, episode=None):
    """Get cached M3U8 URL from disk"""
    cache_key = get_cache_key(imdb_id, season, episode)
    cache_file = M3U8_CACHE_DIR / f"{cache_key}.txt"
    
    if cache_file.exists():
        # Check if cache is still valid (20 minutes)
        file_age = time.time() - cache_file.stat().st_mtime
        if file_age < 1200:  # 20 minutes
            try:
                with open(cache_file, 'r') as f:
                    m3u8_url = f.read().strip()
                    log(f"M3U8 cache HIT: {cache_key}")
                    return m3u8_url
            except Exception as e:
                log(f"M3U8 cache read error: {e}")
        else:
            # Cache expired, delete it
            cache_file.unlink()
            log(f"M3U8 cache EXPIRED: {cache_key}")
    
    return None

def cache_m3u8(imdb_id, m3u8_url, season=None, episode=None):
    """Cache M3U8 URL to disk"""
    cache_key = get_cache_key(imdb_id, season, episode)
    cache_file = M3U8_CACHE_DIR / f"{cache_key}.txt"
    
    try:
        with open(cache_file, 'w') as f:
            f.write(m3u8_url)
        log(f"M3U8 cached: {cache_key}")
    except Exception as e:
        log(f"M3U8 cache write error: {e}")

def get_cached_subtitle(imdb_id, season=None, episode=None):
    """Get cached subtitle from disk"""
    cache_key = get_cache_key(imdb_id, season, episode)
    cache_file = SUBTITLE_CACHE_DIR / f"{cache_key}.vtt"
    
    if cache_file.exists():
        log(f"Subtitle cache HIT: {cache_key}")
        return str(cache_file)
    
    return None

def cache_subtitle(imdb_id, subtitle_path, season=None, episode=None):
    """Copy subtitle to cache"""
    cache_key = get_cache_key(imdb_id, season, episode)
    cache_file = SUBTITLE_CACHE_DIR / f"{cache_key}.vtt"
    
    try:
        import shutil
        shutil.copy(subtitle_path, cache_file)
        log(f"Subtitle cached: {cache_key}")
        return str(cache_file)
    except Exception as e:
        log(f"Subtitle cache error: {e}")
        return subtitle_path

# ============================================================================
# PROXY FUNCTIONS FOR STREAMING
# ============================================================================

def get_session():
    """Create requests session with headers"""
    session = requests.Session()
    session.headers.update({
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        'Origin': 'https://cloudnestra.com',
        'Referer': 'https://cloudnestra.com/'
    })
    if USE_TOR:
        session.proxies = {'http': TOR_PROXY, 'https': TOR_PROXY}
    return session

def rewrite_m3u8(content, base_url, proxy_base):
    """Rewrite M3U8 playlist to proxy all URLs"""
    lines = content.split('\n')
    rewritten = []
    
    for line in lines:
        line = line.strip()
        if not line or (line.startswith('#') and 'URI=' not in line):
            rewritten.append(line)
            continue
        
        if 'URI=' in line:
            uri_match = re.search(r'URI="([^"]+)"', line)
            if uri_match:
                original_uri = uri_match.group(1)
                absolute_uri = urljoin(base_url, original_uri)
                proxied_uri = f"{proxy_base}/proxy?url={absolute_uri}"
                line = line.replace(f'URI="{original_uri}"', f'URI="{proxied_uri}"')
            rewritten.append(line)
            continue
        
        if not line.startswith('#'):
            absolute_url = urljoin(base_url, line)
            proxied_url = f"{proxy_base}/proxy?url={absolute_url}"
            rewritten.append(proxied_url)
        else:
            rewritten.append(line)
    
    return '\n'.join(rewritten)

# ============================================================================
# ROUTES
# ============================================================================

@app.route('/')
def index():
    """Landing page"""
    return render_template('index.html')

@app.route('/browse')
def browse():
    """Browse page"""
    return render_template('browse.html')

@app.route('/player/<imdb_id>')
def player(imdb_id):
    """Video player page"""
    return render_template('player.html', imdb_id=imdb_id)

@app.route('/download')
def download_page():
    """Download progress page"""
    return render_template('download.html')

# ============================================================================
# API ROUTES
# ============================================================================

@app.route('/api/search')
def api_search():
    """Search content"""
    query = request.args.get('q', '')
    if len(query) < 2:
        return jsonify({'results': []})
    
    results = search_content(query)
    return jsonify({'results': results})

@app.route('/api/details/<imdb_id>')
def api_details(imdb_id):
    """Get content details and cache metadata"""
    # Check cache first
    cached = get_cached_metadata(imdb_id)
    if cached:
        log(f"Metadata cache HIT: {imdb_id}")
        return jsonify(cached)
    
    # Fetch from OMDb
    details = get_details(imdb_id)
    if details:
        cache_metadata(imdb_id, details)
        return jsonify(details)
    
    return jsonify({'error': 'Not found'}), 404

@app.route('/api/trending')
def api_trending():
    """Get trending content"""
    results = get_trending()
    return jsonify({'results': results})

@app.route('/api/genre/<genre>')
def api_genre(genre):
    """Get content by genre"""
    results = get_by_genre(genre)
    return jsonify({'results': results})

# ============================================================================
# STREAMING ENDPOINTS
# ============================================================================

@app.route('/api/stream', methods=['POST'])
def api_stream():
    """Start M3U8 & subtitle extraction for streaming"""
    data = request.json
    imdb_id = data.get('imdb_id')
    season = data.get('season')
    episode = data.get('episode')
    
    if not imdb_id:
        return jsonify({'error': 'IMDb ID required'}), 400
    
    stream_id = str(uuid.uuid4())[:8]
    
    # Check if M3U8 is already cached
    cached_m3u8 = get_cached_m3u8(imdb_id, season, episode)
    cached_subtitle = get_cached_subtitle(imdb_id, season, episode)
    
    if cached_m3u8:
        # Return immediately with cached data
        log(f"Stream cache HIT: {imdb_id}")
        return jsonify({
            'stream_id': stream_id,
            'status': 'ready',
            'm3u8_url': cached_m3u8,
            'subtitle_url': cached_subtitle,
            'cached': True
        })
    
    # Start extraction in background
    stream_progress[stream_id] = {
        'status': 'extracting',
        'progress': 0,
        'm3u8_url': None,
        'subtitle_url': None,
        'error': None
    }
    
    log(f"Stream extraction started: {stream_id} ({imdb_id})")
    
    def extract_stream():
        try:
            downloader = VideoDownloader(stream_id, TOR_PROXY if USE_TOR else None)
            
            # Get metadata for subtitle download
            metadata = get_cached_metadata(imdb_id)
            title = metadata.get('Title', 'Unknown') if metadata else 'Unknown'
            
            # Update progress
            stream_progress[stream_id]['status'] = 'Finding source...'
            stream_progress[stream_id]['progress'] = 20
            
            # Get M3U8
            if season and episode:
                m3u8_url = asyncio.run(downloader.get_m3u8_url(imdb_id, int(season), int(episode)))
            else:
                m3u8_url = asyncio.run(downloader.get_m3u8_url(imdb_id))
            
            if not m3u8_url:
                stream_progress[stream_id]['status'] = 'error'
                stream_progress[stream_id]['error'] = 'Could not extract M3U8'
                log(f"Stream extraction FAILED: {stream_id}")
                return
            
            # Cache M3U8
            cache_m3u8(imdb_id, m3u8_url, season, episode)
            
            stream_progress[stream_id]['m3u8_url'] = m3u8_url
            stream_progress[stream_id]['progress'] = 60
            stream_progress[stream_id]['status'] = 'Downloading subtitle...'
            
            # Download subtitle
            subtitle_path = downloader.download_subtitles_smart(
                title,
                int(season) if season else None,
                int(episode) if episode else None
            )
            
            if subtitle_path:
                # Cache subtitle
                cached_sub_path = cache_subtitle(imdb_id, subtitle_path, season, episode)
                stream_progress[stream_id]['subtitle_url'] = cached_sub_path
            
            stream_progress[stream_id]['status'] = 'ready'
            stream_progress[stream_id]['progress'] = 100
            log(f"Stream extraction SUCCESS: {stream_id}")
            
        except Exception as e:
            stream_progress[stream_id]['status'] = 'error'
            stream_progress[stream_id]['error'] = str(e)
            log(f"Stream extraction ERROR: {stream_id} - {e}")
            import traceback
            traceback.print_exc()
    
    Thread(target=extract_stream, daemon=True).start()
    
    return jsonify({
        'stream_id': stream_id,
        'status': 'extracting'
    })

@app.route('/api/stream-status/<stream_id>')
def api_stream_status(stream_id):
    """Check stream extraction status"""
    if stream_id not in stream_progress:
        return jsonify({'error': 'Stream not found'}), 404
    
    return jsonify(stream_progress[stream_id])

@app.route('/proxy')
def proxy():
    """Proxy M3U8 and video segments"""
    target_url = request.args.get('url')
    if not target_url:
        return "Missing URL", 400
    
    try:
        session = get_session()
        response = session.get(target_url, timeout=30, stream=True)
        content_type = response.headers.get('Content-Type', '')
        
        is_m3u8 = '.m3u8' in target_url or 'mpegurl' in content_type
        
        if is_m3u8:
            content = response.text
            base_url = target_url.rsplit('/', 1)[0] + '/'
            proxy_base = f"http://{request.host}"
            rewritten_content = rewrite_m3u8(content, base_url, proxy_base)
            
            return Response(
                rewritten_content,
                mimetype='application/vnd.apple.mpegurl',
                headers={'Access-Control-Allow-Origin': '*'}
            )
        else:
            def generate():
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        yield chunk
            
            return Response(
                generate(),
                mimetype=response.headers.get('Content-Type', 'application/octet-stream'),
                headers={'Access-Control-Allow-Origin': '*'}
            )
    except Exception as e:
        log(f"Proxy error: {str(e)}")
        return f"Error: {str(e)}", 500

@app.route('/subtitle/<imdb_id>')
def serve_subtitle(imdb_id):
    """Serve cached subtitle"""
    season = request.args.get('season')
    episode = request.args.get('episode')
    
    subtitle_path = get_cached_subtitle(
        imdb_id,
        int(season) if season else None,
        int(episode) if episode else None
    )
    
    if not subtitle_path or not os.path.exists(subtitle_path):
        return "Subtitle not found", 404
    
    try:
        with open(subtitle_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        return Response(
            content,
            mimetype='text/vtt',
            headers={
                'Access-Control-Allow-Origin': '*',
                'Content-Type': 'text/vtt; charset=utf-8'
            }
        )
    except Exception as e:
        log(f"Subtitle serve error: {e}")
        return f"Error: {str(e)}", 500

# ============================================================================
# DOWNLOAD ENDPOINTS
# ============================================================================

@app.route('/api/download', methods=['POST'])
def api_download():
    """Start download - creates ZIP with video and subtitle"""
    data = request.json
    imdb_id = data.get('imdb_id')
    title = data.get('title')
    content_type = data.get('type')
    season = data.get('season')
    episode = data.get('episode')
    
    if not imdb_id:
        return jsonify({'error': 'IMDb ID required'}), 400
    
    download_id = str(uuid.uuid4())[:8]
    download_progress[download_id] = {
        'status': 'Starting...',
        'progress': 0,
        'complete': False,
        'filename': None,
        'ready_to_download': False
    }
    
    log(f"Download started: {download_id} - {title}")
    
    def do_download():
        try:
            downloader = VideoDownloader(download_id, TOR_PROXY if USE_TOR else None)
            
            # Get metadata if not provided
            if not title:
                metadata = get_cached_metadata(imdb_id)
                title_to_use = metadata.get('Title', 'Unknown') if metadata else 'Unknown'
            else:
                title_to_use = title
            
            # Prepare filename
            if content_type == 'series':
                season_int = int(season) if season else 1
                episode_int = int(episode) if episode else 1
                base_name = f"{title_to_use.replace(' ', '_')}_S{season_int:02d}E{episode_int:02d}"
            else:
                base_name = f"{title_to_use.replace(' ', '_')}"
                season_int = None
                episode_int = None
            
            video_file = DOWNLOADS_DIR / f"{download_id}_{base_name}.mp4"
            zip_file = DOWNLOADS_DIR / f"{download_id}_{base_name}.zip"
            
            # Check cached M3U8
            cached_m3u8 = get_cached_m3u8(imdb_id, season_int, episode_int)
            
            if cached_m3u8:
                m3u8_url = cached_m3u8
                log(f"Using cached M3U8 for download: {download_id}")
                download_progress[download_id]['progress'] = 30
            else:
                # Get M3U8
                download_progress[download_id]['status'] = 'Finding source...'
                download_progress[download_id]['progress'] = 10
                
                if content_type == 'series':
                    m3u8_url = asyncio.run(downloader.get_m3u8_url(imdb_id, season_int, episode_int))
                else:
                    m3u8_url = asyncio.run(downloader.get_m3u8_url(imdb_id))
                
                if not m3u8_url:
                    download_progress[download_id]['status'] = 'Source not found'
                    download_progress[download_id]['progress'] = 0
                    return
                
                # Cache it for future use
                cache_m3u8(imdb_id, m3u8_url, season_int, episode_int)
                download_progress[download_id]['progress'] = 30
            
            # Download video
            download_progress[download_id]['status'] = 'Downloading video...'
            success = downloader.download_video(m3u8_url, str(video_file))
            
            if not success:
                download_progress[download_id]['status'] = 'Download failed'
                download_progress[download_id]['progress'] = 0
                return
            
            download_progress[download_id]['progress'] = 70
            
            # Create ZIP with video and subtitle
            download_progress[download_id]['status'] = 'Creating ZIP with subtitle...'
            download_progress[download_id]['progress'] = 80
            
            zip_success = downloader.create_zip_with_subtitle(
                str(video_file),
                str(zip_file),
                title_to_use,
                season_int,
                episode_int,
                imdb_id
            )
            
            if not zip_success:
                download_progress[download_id]['status'] = 'ZIP creation failed'
                download_progress[download_id]['progress'] = 70
                return
            
            # Cleanup video file (keep ZIP only)
            try:
                os.remove(str(video_file))
            except Exception as e:
                log(f"Warning: Could not delete video file: {e}")
            
            # Schedule ZIP cleanup after 4 hours
            zip_cleanup_schedule[str(zip_file)] = time.time() + 14400  # 4 hours
            
            # Mark as complete
            download_progress[download_id]['status'] = 'Complete - Ready to download'
            download_progress[download_id]['complete'] = True
            download_progress[download_id]['progress'] = 100
            download_progress[download_id]['filename'] = zip_file.name
            download_progress[download_id]['ready_to_download'] = True
            
            log(f"Download SUCCESS: {download_id} - {zip_file.name}")
            
        except Exception as e:
            download_progress[download_id]['status'] = f'Error: {str(e)[:100]}'
            download_progress[download_id]['progress'] = 0
            log(f"Download ERROR: {download_id} - {e}")
            import traceback
            traceback.print_exc()
    
    Thread(target=do_download, daemon=True).start()
    
    return jsonify({'download_id': download_id})

@app.route('/api/progress/<download_id>')
def api_progress(download_id):
    """Get download progress"""
    if download_id not in download_progress:
        return jsonify({'status': 'Not found', 'progress': 0, 'complete': False}), 404
    return jsonify(download_progress[download_id])

@app.route('/api/download-file/<filename>')
def api_download_file(filename):
    """Download file"""
    file_path = DOWNLOADS_DIR / filename
    if file_path.exists():
        log(f"Serving file: {filename}")
        return send_file(file_path, as_attachment=True)
    return jsonify({'error': 'File not found'}), 404

# ============================================================================
# CLEANUP TASKS
# ============================================================================

def cleanup_scheduled_files():
    """Delete ZIPs after 4 hours and expired M3U8 cache"""
    while True:
        time.sleep(300)  # Check every 5 minutes
        current_time = time.time()
        
        # Clean ZIP files
        files_to_delete = []
        for file_path, delete_time in list(zip_cleanup_schedule.items()):
            if current_time >= delete_time:
                try:
                    if Path(file_path).exists():
                        os.remove(file_path)
                        log(f"Cleaned ZIP (4hr): {Path(file_path).name}")
                    files_to_delete.append(file_path)
                except Exception as e:
                    log(f"Cleanup error: {e}")
        
        for file_path in files_to_delete:
            del zip_cleanup_schedule[file_path]
        
        # Clean expired M3U8 cache (older than 20 minutes)
        try:
            for m3u8_file in M3U8_CACHE_DIR.glob('*.txt'):
                file_age = current_time - m3u8_file.stat().st_mtime
                if file_age > 1200:  # 20 minutes
                    m3u8_file.unlink()
                    log(f"Cleaned M3U8 cache: {m3u8_file.name}")
        except Exception as e:
            log(f"M3U8 cleanup error: {e}")

if __name__ == '__main__':
    # Start cleanup thread
    Thread(target=cleanup_scheduled_files, daemon=True).start()
    
    log("="*60)
    log("🚀 STREAMING APP SERVER")
    log("="*60)
    log(f"📡 http://{HOST}:{PORT}")
    log(f"💾 Downloads: {DOWNLOADS_DIR.absolute()}")
    log(f"📁 M3U8 Cache: {M3U8_CACHE_DIR.absolute()}")
    log(f"📁 Subtitle Cache: {SUBTITLE_CACHE_DIR.absolute()}")
    log("="*60)
    
    app.run(host=HOST, port=PORT, debug=DEBUG, threaded=True)