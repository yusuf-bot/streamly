#!/usr/bin/env python3
"""
M3U8 URL Extractor
Extracts M3U8 streaming URL and saves to test.txt
"""
import subprocess
import re
import asyncio
from pathlib import Path

# Configuration
IMDB_ID = "tt0386676"  # The Office
SEASON = 1
EPISODE = 2
USE_TOR = False  # Set to True if you want to use Tor
TOR_PROXY = "socks5://127.0.0.1:9050"

print("="*70)
print("M3U8 URL EXTRACTOR")
print("="*70)
print(f"IMDb: {IMDB_ID}")
print(f"Season: {SEASON}, Episode: {EPISODE}")
print(f"Tor: {USE_TOR}")
print("="*70)

def get_iframe_url():
    """Get iframe URL from VidSrc"""
    print("\n[1/2] Getting iframe URL...")
    
    vidsrc_url = f"https://vidsrc.io/embed/tv?imdb={IMDB_ID}&season={SEASON}&episode={EPISODE}"
    
    curl_cmd = ['curl', '-s', vidsrc_url, '-H', 'User-Agent: Mozilla/5.0', '-L']
    
    if USE_TOR:
        curl_cmd.extend(['-x', TOR_PROXY])
        print("Using Tor proxy...")
    
    try:
        result = subprocess.run(curl_cmd, capture_output=True, text=True, timeout=30)
        matches = re.findall(r'cloudnestra\.com/rcp/([^"]+)"', result.stdout)
        
        if matches:
            iframe_url = 'https://cloudnestra.com/rcp/' + matches[0]
            print(f"✓ Found iframe URL")
            return iframe_url
        else:
            print("✗ No iframe found")
            return None
    except Exception as e:
        print(f"✗ Error: {e}")
        return None

async def get_m3u8_url(iframe_url):
    """Extract M3U8 URL using Playwright"""
    print("\n[2/2] Extracting M3U8 URL...")
    
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        print("✗ Playwright not installed")
        print("Install with: pip install playwright")
        print("Then run: playwright install chromium")
        return None
    
    m3u8_url = None
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        
        context_options = {
            'viewport': {'width': 1920, 'height': 1080},
            'user_agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        }
        
        if USE_TOR:
            context_options['proxy'] = {'server': TOR_PROXY}
        
        context = await browser.new_context(**context_options)
        page = await context.new_page()
        
        await page.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
        """)
        
        def handle_request(request):
            nonlocal m3u8_url
            if '.m3u8' in request.url and not m3u8_url:
                m3u8_url = request.url
                print(f"✓ Captured M3U8 URL!")
        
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
    
    return m3u8_url

async def main():
    # Step 1: Get iframe URL
    iframe_url = get_iframe_url()
    if not iframe_url:
        print("\n✗ Failed to get iframe URL")
        return
    
    # Step 2: Extract M3U8 URL
    m3u8_url = await get_m3u8_url(iframe_url)
    
    if m3u8_url:
        print("\n" + "="*70)
        print("SUCCESS!")
        print("="*70)
        print(f"\nCloudnestra URL:\n{iframe_url}")
        print(f"\nM3U8 URL:\n{m3u8_url}")
        
        # Save both to file
        with open('test.txt', 'w') as f:
            f.write("Cloudnestra URL:\n")
            f.write(iframe_url + "\n\n")
            f.write("M3U8 URL:\n")
            f.write(m3u8_url + "\n")
        
        print(f"\n✓ Saved both URLs to test.txt")
        print("="*70)
    else:
        print("\n✗ Failed to extract M3U8 URL")

if __name__ == "__main__":
    asyncio.run(main())