#!/usr/bin/env python3
"""
All-in-One M3U8 Stream & Subtitle Player - DEBUG VERSION
Extracts M3U8, finds subtitles, and plays everything in one web interface
"""
from flask import Flask, Response, request, jsonify
import requests
import subprocess
import re
import asyncio
from urllib.parse import urljoin
import threading
import time
import sys

app = Flask(__name__)

# ============================================================================
# CONFIGURATION - CHANGE THESE
# ============================================================================
IMDB_ID = "tt0386676"  # The Office
SEASON = 1
EPISODE = 2
PROXY_PORT = 8081
USE_TOR = False
TOR_PROXY = "socks5://127.0.0.1:9050"
OMDB_API_KEY = "612eb370"


# ============================================================================
# GLOBAL VARIABLES
# ============================================================================
current_m3u8_url = None
current_subtitle_url = None
extraction_status = "idle"
extraction_error = None
extraction_log = []

def log(message):
    """Log messages to console and keep in memory"""
    print(f"[LOG] {message}", flush=True)
    extraction_log.append(f"{time.strftime('%H:%M:%S')} - {message}")
    if len(extraction_log) > 50:
        extraction_log.pop(0)

# ============================================================================
# M3U8 EXTRACTION
# ============================================================================

import subprocess

def convert_to_vtt(path):
    vtt = path.rsplit('.',1)[0] + '.vtt'
    subprocess.run(['ffmpeg', '-y', '-i', path, vtt], stdout=subprocess.DEVNULL)
    return vtt


def get_details(imdb_id):
    """Get full details for a title"""
    try:
        url = f"http://www.omdbapi.com/?apikey={OMDB_API_KEY}&i={imdb_id}&plot=full"
        response = requests.get(url, timeout=5)
        data = response.json()
        
        if data.get('Response') == 'True':
            return data
        return None
    except Exception as e:
        print(f"OMDb details error: {e}")
        return None

def download_subtitles_with_subliminal(imdb_id, season, episode):
    """Download subtitles using Subliminal library"""
    log("Downloading subtitles with Subliminal...")
    
    try:
        import subliminal
        from babelfish import Language
        import os
        import tempfile
          # <-- Import your function
        
        # Get show name from OMDb
        log(f"Looking up show details for IMDb ID: {imdb_id}")
        details = get_details(imdb_id)
        
        if not details:
            log("✗ Could not fetch show details from OMDb")
            return None
        
        show_name = details.get('Title', 'Unknown')
        log(f"✓ Found show: {show_name}")
        
        # Clean show name for filename (remove special chars)
        clean_name = show_name.replace(' ', '.').replace(':', '').replace("'", '')
        
        # Create a temporary fake video file for subliminal
        temp_dir = tempfile.gettempdir()
        fake_filename = f"{clean_name}.S{season:02d}E{episode:02d}.mkv"
        fake_video_path = os.path.join(temp_dir, fake_filename)
        
        # Create empty file if it doesn't exist
        if not os.path.exists(fake_video_path):
            open(fake_video_path, 'a').close()
        
        log(f"Created temporary file: {fake_video_path}")
        
        # Scan the video
        video = subliminal.scan_video(fake_video_path)
        # Override with our actual info
        
        log(f"Searching for subtitles: {show_name} S{season:02d}E{episode:02d}")
        
        # Download subtitles
        subtitles = subliminal.download_best_subtitles(
            {video}, 
            {Language('eng')},
            hearing_impaired=False
        )
        
        if video in subtitles and subtitles[video]:
            subtitle = list(subtitles[video])[0]
            
            # Save subtitle
            subliminal.save_subtitles(video, subtitles[video], single=True, directory=temp_dir)
            
            # Find the saved subtitle file
            for ext in ['.srt', '.ass', '.vtt', '.en.srt', '.en.ass']:
                potential_path = fake_video_path.replace('.mkv', ext)
                if os.path.exists(potential_path):
                    log(f"✓ Subtitle downloaded: {potential_path}")
                    return potential_path
            
            log("✓ Subtitles downloaded but file not found")
            return None
        else:
            log("✗ No subtitles found")
            return None
            
    except ImportError as e:
        log(f"✗ Import error: {str(e)}")
        return None
    except Exception as e:
        log(f"✗ Subliminal error: {str(e)}")
        import traceback
        log(traceback.format_exc())
        return None


def get_iframe_url():
    """Get iframe URL from VidSrc"""
    log("Step 1: Getting iframe URL from vidsrc.io...")
    vidsrc_url = f"https://vidsrc.io/embed/tv?imdb={IMDB_ID}&season={SEASON}&episode={EPISODE}"
    log(f"Requesting: {vidsrc_url}")
    
    curl_cmd = ['curl', '-s', vidsrc_url, '-H', 'User-Agent: Mozilla/5.0', '-L']
    
    if USE_TOR:
        curl_cmd.extend(['-x', TOR_PROXY])
    
    try:
        result = subprocess.run(curl_cmd, capture_output=True, text=True, timeout=30)
        matches = re.findall(r'cloudnestra\.com/rcp/([^"]+)"', result.stdout)
        if matches:
            iframe_url = 'https://cloudnestra.com/rcp/' + matches[0]
            log(f"✓ Found iframe: {iframe_url}")
            return iframe_url
        else:
            log("✗ No iframe found in response")
            log(f"Response preview: {result.stdout[:200]}")
            return None
    except Exception as e:
        log(f"✗ Error getting iframe: {str(e)}")
        return None

async def get_m3u8_url(iframe_url):
    """Extract M3U8 URL using Playwright"""
    log("Step 2: Launching browser to extract M3U8...")
    
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        log("✗ Playwright not installed!")
        return None, []
    
    m3u8_url = None
    subtitle_urls = []  # <-- Remove this
    
    try:
        async with async_playwright() as p:
            log("Launching Chromium...")
            browser = await p.chromium.launch(headless=True)
            
            context_options = {
                'viewport': {'width': 1920, 'height': 1080},
                'user_agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            }
            
            if USE_TOR:
                context_options['proxy'] = {'server': TOR_PROXY}
            
            context = await browser.new_context(**context_options)
            page = await context.new_page()
            
            def handle_request(request):
                nonlocal m3u8_url
                url = request.url
                if '.m3u8' in url and not m3u8_url:
                    m3u8_url = url
                    log(f"✓ Captured M3U8: {url[:80]}...")
                # REMOVE the subtitle capture code from here
            
            page.on('request', handle_request)
            
            log(f"Navigating to iframe: {iframe_url}")
            await page.goto(iframe_url, wait_until='domcontentloaded', timeout=20000)
            log("Page loaded, waiting for streams...")
            await page.wait_for_timeout(3000)
            
            if not m3u8_url:
                log("No M3U8 yet, trying to click video...")
                try:
                    await page.click('video', timeout=1000)
                except:
                    await page.mouse.click(640, 360)
                
                for i in range(15):
                    if m3u8_url:
                        break
                    log(f"Waiting... ({i+1}/15)")
                    await page.wait_for_timeout(1000)
            
            await browser.close()
            log("Browser closed")
            
    except Exception as e:
        log(f"✗ Browser error: {str(e)}")
        return None, None  # <-- Change to return None instead of []
    
    return m3u8_url, None  # <-- Change to return None instead of []

def extract_stream_threaded():
    """Background thread to extract M3U8 and subtitles"""
    global current_m3u8_url, current_subtitle_url, extraction_status, extraction_error
    
    log("="*50)
    log("Starting extraction...")
    extraction_status = "extracting"
    extraction_error = None
    
    try:
        # Get iframe URL
        iframe_url = get_iframe_url()
        if not iframe_url:
            extraction_error = "Could not find iframe URL"
            extraction_status = "error"
            log(f"FAILED: {extraction_error}")
            return
        
        # Extract M3U8
        log("Creating asyncio event loop...")
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        m3u8_url, _ = loop.run_until_complete(get_m3u8_url(iframe_url))  # <-- Ignore second return value
        loop.close()
        
        if not m3u8_url:
            extraction_error = "Could not extract M3U8 URL - stream may be protected"
            extraction_status = "error"
            log(f"FAILED: {extraction_error}")
            return
        
        current_m3u8_url = m3u8_url
        
        # Download subtitles with Subliminal
        log("="*50)
        subtitle_path = download_subtitles_with_subliminal(IMDB_ID, SEASON, EPISODE)
        if subtitle_path.endswith('.ass'):
            subtitle_path = convert_to_vtt(subtitle_path)
        current_subtitle_url = subtitle_path  # Store local file path
        
        extraction_status = "ready"
        
        log("="*50)
        log("SUCCESS!")
        log(f"M3U8: {m3u8_url[:100]}...")
        if current_subtitle_url:
            log(f"Subtitle: {current_subtitle_url}")
        else:
            log("No subtitles found")
        log("="*50)
        
    except Exception as e:
        extraction_error = str(e)
        extraction_status = "error"
        log(f"EXCEPTION: {extraction_error}")

# ============================================================================
# PROXY FUNCTIONS
# ============================================================================
def get_session():
    """Create requests session"""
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
# FLASK ROUTES
# ============================================================================
@app.route('/')
def index():
    """Main page with auto-player"""
    return f"""<!DOCTYPE html>
<html>
<head>
    <title>Stream Player</title>
    <link href="https://vjs.zencdn.net/8.10.0/video-js.css" rel="stylesheet">
    <script src="https://vjs.zencdn.net/8.10.0/video.min.js"></script>
</head>
<body style="font-family: monospace; padding: 20px; background: #1a1a1a; color: #fff;">
    <h1>🎬 Stream Player</h1>
    <h2>IMDb: {IMDB_ID} - Season {SEASON} Episode {EPISODE}</h2>
    
    <div id="status" style="background: #2a2a2a; padding: 15px; margin: 10px 0; border-radius: 5px;">
        Status: <span id="status-text">Starting...</span>
    </div>
    
    <div id="logs" style="background: #2a2a2a; padding: 15px; margin: 10px 0; border-radius: 5px; max-height: 200px; overflow-y: auto; font-size: 12px;">
        <strong>Extraction Log:</strong><br>
        <div id="log-content">Waiting for logs...</div>
    </div>
    
    <div id="player-container" style="display:none; margin-top: 20px;">
        <video id="player" class="video-js vjs-default-skin" controls preload="auto" width="100%" height="500">
        </video>
        
        <div style="margin-top: 10px;">
            <button onclick="skipBackward()" style="padding: 10px;">⏪ -10s</button>
            <button onclick="skipForward()" style="padding: 10px;">⏩ +10s</button>
            <button onclick="changeSpeed(0.5)" style="padding: 10px;">🐌 0.5x</button>
            <button onclick="changeSpeed(1.0)" style="padding: 10px;">▶️ 1x</button>
            <button onclick="changeSpeed(1.5)" style="padding: 10px;">🐇 1.5x</button>
            <button onclick="changeSpeed(2.0)" style="padding: 10px;">⚡ 2x</button>
            <button onclick="toggleSubtitles()" style="padding: 10px;">📝 CC</button>
        </div>
    </div>
    
    <script>
        var player;
        var checkInterval;
        var lastLogLength = 0;
        
        function checkStatus() {{
            fetch('/api/status')
                .then(r => r.json())
                .then(data => {{
                    document.getElementById('status-text').textContent = data.status + (data.error ? ' - ' + data.error : '');
                    
                    // Update logs
                    if (data.logs && data.logs.length > lastLogLength) {{
                        var logHtml = data.logs.join('<br>');
                        document.getElementById('log-content').innerHTML = logHtml;
                        lastLogLength = data.logs.length;
                        var logDiv = document.getElementById('logs');
                        logDiv.scrollTop = logDiv.scrollHeight;
                    }}
                    
                    if (data.status === 'ready') {{
                        clearInterval(checkInterval);
                        document.getElementById('status-text').textContent = 'Ready! Loading player...';
                        loadPlayer(data.m3u8_url, data.subtitle_url);
                    }} else if (data.status === 'error') {{
                        clearInterval(checkInterval);
                        document.getElementById('status-text').style.color = '#ff6b6b';
                    }}
                }})
                .catch(err => {{
                    console.error('Status check error:', err);
                    document.getElementById('status-text').textContent = 'Error checking status: ' + err;
                }});
        }}
        
        function loadPlayer(m3u8Url, subtitleAvailable) {{
            console.log('Loading player...');
            console.log('M3U8:', m3u8Url);
            console.log('Subtitle available:', subtitleAvailable);
            
            document.getElementById('player-container').style.display = 'block';
            
            var proxiedM3u8 = window.location.origin + '/proxy?url=' + encodeURIComponent(m3u8Url);
            
            var videoEl = document.getElementById('player');
            
            // Add video source
            var source = document.createElement('source');
            source.src = proxiedM3u8;
            source.type = 'application/x-mpegURL';
            videoEl.appendChild(source);
            
            // Add subtitle track BEFORE initializing Video.js
            if (subtitleAvailable) {{
                var subtitleUrl = window.location.origin + '/proxy-subtitle';
                console.log('Adding subtitle track:', subtitleUrl);
                
                var track = document.createElement('track');
                track.kind = 'subtitles';
                track.label = 'English';
                track.srclang = 'en';
                track.src = subtitleUrl;
                track.default = true;
                videoEl.appendChild(track);
            }}
            
            // NOW initialize Video.js
            player = videojs('player', {{
                controls: true,
                fluid: true,
                playbackRates: [0.5, 1, 1.5, 2]
            }});
            
            // Force subtitles on after player is ready
            player.ready(function() {{
                console.log('Player ready!');
                
                var tracks = player.textTracks();
                console.log('Total text tracks:', tracks.length);
                
                for (var i = 0; i < tracks.length; i++) {{
                    console.log('Track', i, ':', tracks[i].kind, tracks[i].language, tracks[i].label);
                    
                    if (tracks[i].kind === 'subtitles') {{
                        tracks[i].mode = 'showing';
                        console.log('Set subtitle track to showing');
                    }}
                }}
            }});
            
            player.on('error', function() {{
                console.error('Player error:', player.error());
                alert('Playback error: ' + JSON.stringify(player.error()));
            }});
            
            player.on('loadedmetadata', function() {{
                console.log('Metadata loaded');
            }});
            
            document.getElementById('status-text').textContent = 'Playing!';
            document.getElementById('status-text').style.color = '#51cf66';
        }}
        
        function skipForward() {{
            if (player) player.currentTime(player.currentTime() + 10);
        }}
        
        function skipBackward() {{
            if (player) player.currentTime(player.currentTime() - 10);
        }}
        
        function changeSpeed(rate) {{
            if (player) player.playbackRate(rate);
        }}
        
        function toggleSubtitles() {{
            if (!player) return;
            var tracks = player.textTracks();
            for (var i = 0; i < tracks.length; i++) {{
                if (tracks[i].kind === 'subtitles') {{
                    tracks[i].mode = tracks[i].mode === 'showing' ? 'hidden' : 'showing';
                    console.log('Subtitle mode:', tracks[i].mode);
                }}
            }}
        }}
        
        // Start checking status every 2 seconds
        console.log('Starting status checks...');
        checkInterval = setInterval(checkStatus, 2000);
        checkStatus();
        
        // Start extraction
        console.log('Starting extraction...');
        fetch('/api/extract', {{method: 'POST'}})
            .then(r => r.json())
            .then(data => console.log('Extraction started:', data))
            .catch(err => console.error('Failed to start extraction:', err));
    </script>
</body>
</html>
"""


@app.route('/proxy-subtitle')
def proxy_subtitle():
    """Serve local subtitle file"""
    if not current_subtitle_url:
        return "No subtitle available", 404
    
    try:
        import os
        subtitle_path = current_subtitle_url
        
        if not os.path.exists(subtitle_path):
            log(f"Subtitle file not found at: {subtitle_path}")
            return "Subtitle file not found", 404
        
        log(f"Serving subtitle from: {subtitle_path}")
        
        with open(subtitle_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # Determine mimetype based on extension
        if subtitle_path.endswith('.vtt'):
            mimetype = 'text/vtt'
        elif subtitle_path.endswith('.srt'):
            mimetype = 'text/srt'
        elif subtitle_path.endswith('.ass'):
            mimetype = 'text/x-ssa'
        else:
            mimetype = 'text/plain'
        
        return Response(
            content,
            mimetype=mimetype,
            headers={
                'Access-Control-Allow-Origin': '*',
                'Content-Type': f'{mimetype}; charset=utf-8'
            }
        )
    except Exception as e:
        log(f"Subtitle serve error: {str(e)}")
        import traceback
        log(traceback.format_exc())
        return f"Error: {str(e)}", 500

@app.route('/api/extract', methods=['POST'])
def api_extract():
    """Start extraction in background"""
    global extraction_status
    
    log("API: Extract endpoint called")
    
    if extraction_status == "extracting":
        log("API: Extraction already running")
        return jsonify({'status': 'already_running'})
    
    log("API: Starting extraction thread")
    thread = threading.Thread(target=extract_stream_threaded, daemon=True)
    thread.start()
    
    return jsonify({'status': 'started'})

@app.route('/api/status')
def api_status():
    """Check extraction status"""
    return jsonify({
        'status': extraction_status,
        'error': extraction_error,
        'm3u8_url': current_m3u8_url,
        'subtitle_url': current_subtitle_url,
        'logs': extraction_log
    })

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


if __name__ == "__main__":
    print("="*70)
    print("ALL-IN-ONE STREAM PLAYER - DEBUG MODE")
    print("="*70)
    print(f"IMDb: {IMDB_ID}")
    print(f"Season: {SEASON}, Episode: {EPISODE}")
    print(f"Starting server on http://localhost:{PROXY_PORT}")
    print("="*70)
    print("\nOpen your browser and go to:")
    print(f"http://localhost:{PROXY_PORT}")
    print("="*70)
    print("\nWatching for logs...\n")
    sys.stdout.flush()
    
    app.run(
        host="0.0.0.0",
        port=PROXY_PORT,
        debug=False,
        threaded=True
    )

