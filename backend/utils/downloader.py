"""
backend/utils/downloader.py - Video downloader with smart subtitle support
"""

import subprocess
import re
import asyncio
import os
import zipfile
from pathlib import Path
import time
import shutil
import tempfile

class VideoDownloader:
    def __init__(self, download_id, tor_proxy=None):
        self.download_id = download_id
        self.tor_proxy = tor_proxy
    
    def log(self, message):
        timestamp = time.strftime('%H:%M:%S')
        print(f"[{timestamp}] [{self.download_id}] {message}")
    
    async def get_m3u8_url(self, imdb_id, season=None, episode=None):
        """Get M3U8 URL from VidSrc - with retries"""
        self.log("Finding video source...")
        
        if season and episode:
            vidsrc_url = f"https://vidsrc.io/embed/tv?imdb={imdb_id}&season={season}&episode={episode}"
        else:
            vidsrc_url = f"https://vidsrc.io/embed/movie?imdb={imdb_id}"
        
        # Get iframe URL with retries
        iframe_url = None
        for attempt in range(3):
            curl_cmd = ['curl', '-s', vidsrc_url, '-H', 'User-Agent: Mozilla/5.0', '-L']
            if self.tor_proxy:
                curl_cmd.extend(['-x', self.tor_proxy])
            
            try:
                result = subprocess.run(curl_cmd, capture_output=True, text=True, timeout=30)
                matches = re.findall(r'cloudnestra\.com/rcp/([^"]+)"', result.stdout)
                
                if matches:
                    iframe_url = 'https://cloudnestra.com/rcp/' + matches[0]
                    self.log(f"Found iframe (attempt {attempt + 1})")
                    break
                else:
                    self.log(f"No iframe (attempt {attempt + 1}/3)")
                    if attempt < 2:
                        await asyncio.sleep(2)
            except Exception as e:
                self.log(f"Curl error (attempt {attempt + 1}/3): {e}")
                if attempt < 2:
                    await asyncio.sleep(2)
        
        if not iframe_url:
            self.log("Failed to get iframe after 3 attempts")
            return None
        
        # Extract M3U8 with Playwright
        from playwright.async_api import async_playwright
        
        m3u8_url = None
        
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=['--disable-blink-features=AutomationControlled', '--no-sandbox']
            )
            
            context_options = {
                'viewport': {'width': 1920, 'height': 1080},
                'user_agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            }
            
            if self.tor_proxy:
                context_options['proxy'] = {'server': self.tor_proxy}
            
            context = await browser.new_context(**context_options)
            page = await context.new_page()
            
            await page.add_init_script("""
                Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
                window.chrome = {runtime: {}};
            """)
            
            def handle_request(request):
                nonlocal m3u8_url
                if '.m3u8' in request.url and not m3u8_url:
                    m3u8_url = request.url
                    self.log("Captured M3U8!")
            
            page.on('request', handle_request)
            
            try:
                await page.goto(iframe_url, wait_until='domcontentloaded', timeout=20000)
            except:
                pass
            
            await page.wait_for_timeout(3000)
            
            if not m3u8_url:
                try:
                    await page.click('video', timeout=1000)
                except:
                    await page.mouse.click(640, 360)
                
                for _ in range(15):
                    if m3u8_url:
                        break
                    await page.wait_for_timeout(1000)
            
            await browser.close()
        
        if m3u8_url:
            self.log("M3U8 obtained successfully")
        else:
            self.log("Failed to capture M3U8")
        
        return m3u8_url
    
    def download_video(self, m3u8_url, output_file):
        """Download video using N_m3u8DL-RE"""
        self.log("Starting download with N_m3u8DL-RE...")
        
        # Check if N_m3u8DL-RE is installed
        if not shutil.which('N_m3u8DL-RE'):
            self.log("❌ N_m3u8DL-RE not installed")
            self.log("   Download: https://github.com/nilaoda/N_m3u8DL-RE/releases")
            return False
        
        start_time = time.time()
        
        output_path = Path(output_file)
        output_name = output_path.stem
        output_dir = output_path.parent
        
        # Clean up any existing files
        for ext in ['.mp4', '.mkv', '.ts']:
            existing = output_dir / f"{output_name}{ext}"
            if existing.exists():
                existing.unlink()
        
        # N_m3u8DL-RE command
        n_m3u8_cmd = [
            'N_m3u8DL-RE',
            m3u8_url,
            '--save-name', output_name,
            '--save-dir', str(output_dir),
            '--thread-count', '64',
            '--download-retry-count', '20',
            '--select-video', 'res="1280x720":for=best',
            '--select-audio', 'codec=aac:for=best',
            '--no-log',
            '--concurrent-download',
            '--no-date-info',
            '--header', 'Referer: https://cloudnestra.com/',
            '--header', 'Origin: https://cloudnestra.com',
            '--header', 'User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        ]
        
        if self.tor_proxy:
            n_m3u8_cmd.extend(['--custom-proxy', self.tor_proxy])
        
        try:
            self.log("Running N_m3u8DL-RE (720p, 64 threads)...")
            result = subprocess.run(
                n_m3u8_cmd,
                capture_output=True,
                text=True,
                timeout=1800  # 30 min timeout
            )
            
            # Find downloaded file
            downloaded_file = None
            for ext in ['.mp4', '.mkv', '.ts']:
                possible_file = output_dir / f"{output_name}{ext}"
                if possible_file.exists() and possible_file.stat().st_size > 1000:
                    downloaded_file = possible_file
                    break
            
            if downloaded_file:
                # Rename to expected output_file if different
                if downloaded_file != output_path:
                    if output_path.exists():
                        output_path.unlink()
                    downloaded_file.rename(output_path)
                    downloaded_file = output_path
                
                file_size = downloaded_file.stat().st_size / (1024 * 1024)
                elapsed = time.time() - start_time
                speed = file_size / elapsed if elapsed > 0 else 0
                
                self.log(f"✅ Downloaded: {file_size:.1f}MB in {elapsed:.0f}s ({speed:.2f}MB/s)")
                return True
            else:
                self.log(f"❌ N_m3u8DL-RE failed - no output file")
                if result.stderr:
                    error_lines = result.stderr.strip().split('\n')
                    for line in error_lines[-5:]:
                        self.log(f"   {line}")
                return False
        
        except subprocess.TimeoutExpired:
            self.log("❌ Download timeout (30 minutes)")
            return False
        except FileNotFoundError:
            self.log("❌ N_m3u8DL-RE not found")
            return False
        except Exception as e:
            self.log(f"❌ Unexpected error: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    def convert_to_vtt(self, subtitle_path):
        """Convert subtitle to VTT format using ffmpeg"""
        if subtitle_path.endswith('.vtt'):
            return subtitle_path
        
        vtt_path = subtitle_path.rsplit('.', 1)[0] + '.vtt'
        
        try:
            subprocess.run(
                ['ffmpeg', '-y', '-i', subtitle_path, vtt_path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=30
            )
            
            if os.path.exists(vtt_path):
                self.log(f"Converted to VTT: {Path(vtt_path).name}")
                return vtt_path
            else:
                self.log("VTT conversion failed")
                return subtitle_path
        except Exception as e:
            self.log(f"VTT conversion error: {e}")
            return subtitle_path
    
    def download_subtitles_smart(self, title, season=None, episode=None):
        """Download subtitles using Subliminal - smart caching"""
        self.log("Downloading subtitles with Subliminal...")
        
        try:
            import subliminal
            from babelfish import Language
            import tempfile
        except ImportError:
            self.log("❌ Subliminal not installed")
            self.log("   Run: pip install subliminal")
            return None
        
        try:
            # Clean title for filename
            clean_title = title.replace(' ', '.').replace(':', '').replace("'", '')
            
            # Create temporary fake video file
            temp_dir = tempfile.gettempdir()
            
            if season is not None and episode is not None:
                fake_filename = f"{clean_title}.S{season:02d}E{episode:02d}.mkv"
            else:
                fake_filename = f"{clean_title}.mkv"
            
            fake_video_path = os.path.join(temp_dir, fake_filename)
            
            # Create empty file
            if not os.path.exists(fake_video_path):
                open(fake_video_path, 'a').close()
            
            self.log(f"Scanning for: {title}")
            if season and episode:
                self.log(f"  Season {season}, Episode {episode}")
            
            # Scan video
            video = subliminal.scan_video(fake_video_path)
            
            # Download best English subtitle
            subtitles = subliminal.download_best_subtitles(
                {video},
                {Language('eng')},
                hearing_impaired=False
            )
            
            if video in subtitles and subtitles[video]:
                # Save subtitle
                subliminal.save_subtitles(video, subtitles[video], single=True, directory=temp_dir)
                
                # Find saved subtitle
                for ext in ['.srt', '.ass', '.vtt', '.en.srt', '.en.ass']:
                    potential_path = fake_video_path.replace('.mkv', ext)
                    if os.path.exists(potential_path):
                        self.log(f"✅ Subtitle downloaded: {Path(potential_path).name}")
                        
                        # Convert to VTT if needed
                        if potential_path.endswith('.ass') or potential_path.endswith('.srt'):
                            vtt_path = self.convert_to_vtt(potential_path)
                            return vtt_path
                        
                        return potential_path
                
                self.log("⚠️ Subtitle downloaded but file not found")
                return None
            else:
                self.log("⚠️ No English subtitles found")
                return None
        
        except ImportError as e:
            self.log(f"❌ Import error: {str(e)}")
            return None
        except Exception as e:
            self.log(f"❌ Subtitle error: {str(e)}")
            import traceback
            traceback.print_exc()
            return None
    
    def create_zip_with_subtitle(self, video_file, output_zip, title, season=None, episode=None, imdb_id=None):
        """Create ZIP with video and subtitle"""
        self.log("Creating ZIP with video and subtitle...")
        
        try:
            if not os.path.exists(video_file):
                self.log(f"❌ Video file doesn't exist: {video_file}")
                return False
            from pathlib import Path
            video_path = Path(video_file)
            base_name = video_path.stem
            video_ext = video_path.suffix
            
            # Check if subtitle is already cached
            subtitle_path = None
            if imdb_id:
                # Import cache function from server
                
                cache_dir = Path(__file__).parent.parent / 'cache' / 'subtitles'
                
                if season and episode:
                    cache_key = f"{imdb_id}_s{season:02d}e{episode:02d}"
                else:
                    cache_key = imdb_id
                
                cached_subtitle = cache_dir / f"{cache_key}.vtt"
                
                if cached_subtitle.exists():
                    subtitle_path = str(cached_subtitle)
                    self.log(f"Using cached subtitle: {cached_subtitle.name}")
            
            # Download subtitle if not cached
            if not subtitle_path:
                subtitle_path = self.download_subtitles_smart(title, season, episode)
            
            # Create ZIP
            with zipfile.ZipFile(output_zip, 'w', zipfile.ZIP_STORED) as zipf:
                # Add video
                zipf.write(video_file, f"{base_name}{video_ext}")
                self.log(f"   ✅ Added video: {base_name}{video_ext}")
                
                # Add subtitle if available
                if subtitle_path and os.path.exists(subtitle_path):
                    # Determine subtitle extension
                    sub_ext = Path(subtitle_path).suffix
                    srt_filename = f"{base_name}{sub_ext}"
                    
                    with open(subtitle_path, 'r', encoding='utf-8') as sub_file:
                        subtitle_content = sub_file.read()
                    
                    zipf.writestr(srt_filename, subtitle_content)
                    self.log(f"   ✅ Added subtitle: {srt_filename}")
                else:
                    self.log(f"   ⚠️ No subtitle included")
            
            zip_size = os.path.getsize(output_zip) / (1024 * 1024)
            self.log(f"✅ ZIP created: {zip_size:.1f}MB")
            
            return True
        
        except Exception as e:
            self.log(f"❌ ZIP creation failed: {e}")
            import traceback
            traceback.print_exc()
            return False