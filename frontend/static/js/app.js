// frontend/static/js/app.js - COMPLETE FILE

const API_BASE = '';

// ==========================================
// DOWNLOAD MANAGER - Background Downloads
// ==========================================

const downloadManager = {
    downloads: {},
    isOpen: false,
    
    init() {
        const saved = localStorage.getItem('downloads');
        if (saved) {
            this.downloads = JSON.parse(saved);
            // Resume polling for active downloads
            Object.keys(this.downloads).forEach(id => {
                if (this.downloads[id].status === 'processing') {
                    this.startPolling(id);
                }
            });
        }
        this.render();
    },
    
    add(downloadId, data) {
        this.downloads[downloadId] = {
            id: downloadId,
            title: data.title,
            type: data.type,
            season: data.season,
            episode: data.episode,
            status: 'processing',
            progress: 0,
            statusText: 'Starting...',
            filename: null,
            timestamp: Date.now()
        };
        this.save();
        this.render();
        this.startPolling(downloadId);
    },
    
    update(downloadId, updates) {
        if (this.downloads[downloadId]) {
            Object.assign(this.downloads[downloadId], updates);
            this.save();
            this.render();
        }
    },
    
    remove(downloadId) {
        delete this.downloads[downloadId];
        this.save();
        this.render();
    },
    
    save() {
        localStorage.setItem('downloads', JSON.stringify(this.downloads));
    },
    
    toggle() {
        this.isOpen = !this.isOpen;
        const sidebar = document.getElementById('downloadSidebar');
        if (sidebar) {
            sidebar.classList.toggle('open', this.isOpen);
        }
    },
    
    // REPLACE the startPolling method (around line 44 in downloadManager object):

    async startPolling(downloadId) {
        const poll = async () => {
            try {
                const response = await fetch(`${API_BASE}/api/progress/${downloadId}`);
                const data = await response.json();
                
                const download = this.downloads[downloadId];
                if (!download) return;
                
                // Estimate progress
                let progress = data.progress || 0;
                
                this.update(downloadId, {
                    status: data.complete ? 'complete' : (data.status.includes('failed') || data.status.includes('Error')) ? 'error' : 'processing',
                    progress: progress,
                    statusText: data.status,
                    filename: data.filename
                });
                
                // AUTO-DOWNLOAD when ready
                if (data.ready_to_download && data.filename && !download.autoDownloadTriggered) {
                    // Mark as triggered to prevent multiple downloads
                    this.downloads[downloadId].autoDownloadTriggered = true;
                    this.save();
                    
                    // Show notification
                    showToast('Download complete! Starting download to your device...', 'success');
                    
                    // Trigger browser download after 1 second
                    setTimeout(() => {
                        window.location.href = `${API_BASE}/api/download-file/${data.filename}`;
                    }, 1000);
                    
                    // Continue polling for UI updates
                    setTimeout(poll, 3000);
                } else if (data.complete) {
                    showToast('Download complete: ' + download.title, 'success');
                } else if (data.status.includes('failed') || data.status.includes('Error')) {
                    showToast('Download failed: ' + download.title, 'error');
                } else {
                    setTimeout(poll, 3000);
                }
            } catch (error) {
                console.error('Polling error:', error);
                setTimeout(poll, 5000);
            }
        };
        poll();
    },
    
    render() {
        // Render floating button
        const existingBtn = document.getElementById('downloadManagerBtn');
        if (!existingBtn) {
            const btn = document.createElement('div');
            btn.id = 'downloadManagerBtn';
            btn.className = 'download-manager-btn';
            btn.onclick = () => this.toggle();
            btn.innerHTML = `
                <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor">
                    <path d="M12 15.575q-.2 0-.375-.063-.175-.062-.325-.212l-3.6-3.6q-.275-.275-.275-.7 0-.425.275-.7.275-.275.712-.288.438-.012.713.263L11 12.15V5q0-.425.288-.713Q11.575 4 12 4t.713.287Q13 4.575 13 5v7.15l1.875-1.875q.275-.275.713-.263.437.013.712.288.275.275.275.7 0 .425-.275.7l-3.6 3.6q-.15.15-.325.212-.175.063-.375.063ZM6 20q-.825 0-1.412-.587Q4 18.825 4 18v-2q0-.425.287-.713Q4.575 15 5 15t.713.287Q6 15.575 6 16v2h12v-2q0-.425.288-.713Q18.575 15 19 15t.712.287Q20 15.575 20 16v2q0 .825-.587 1.413Q18.825 20 18 20Z"/>
                </svg>
            `;
            document.body.appendChild(btn);
        }
        
        // Update badge
        const activeCount = Object.values(this.downloads).filter(d => d.status === 'processing').length;
        const errorCount = Object.values(this.downloads).filter(d => d.status === 'error').length;
        
        let existingBadge = document.querySelector('.download-badge');
        if (activeCount > 0 || errorCount > 0) {
            if (!existingBadge) {
                existingBadge = document.createElement('div');
                existingBadge.className = 'download-badge';
                document.getElementById('downloadManagerBtn').appendChild(existingBadge);
            }
            existingBadge.textContent = activeCount + errorCount;
            existingBadge.className = errorCount > 0 ? 'download-badge error' : 'download-badge';
        } else if (existingBadge) {
            existingBadge.remove();
        }
        
        // Render sidebar
        let sidebar = document.getElementById('downloadSidebar');
        if (!sidebar) {
            sidebar = document.createElement('div');
            sidebar.id = 'downloadSidebar';
            sidebar.className = 'download-sidebar';
            document.body.appendChild(sidebar);
        }
        
        const downloads = Object.values(this.downloads).sort((a, b) => b.timestamp - a.timestamp);
        
        sidebar.innerHTML = `
            <div class="sidebar-header">
                <h2>Downloads</h2>
                <button class="sidebar-close" onclick="downloadManager.toggle()">×</button>
            </div>
            <div class="sidebar-content">
                ${downloads.length === 0 ? `
                    <div class="empty-downloads">
                        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor">
                            <path d="M12 15.575q-.2 0-.375-.063-.175-.062-.325-.212l-3.6-3.6q-.275-.275-.275-.7 0-.425.275-.7.275-.275.712-.288.438-.012.713.263L11 12.15V5q0-.425.288-.713Q11.575 4 12 4t.713.287Q13 4.575 13 5v7.15l1.875-1.875q.275-.275.713-.263.437.013.712.288.275.275.275.7 0 .425-.275.7l-3.6 3.6q-.15.15-.325.212-.175.063-.375.063ZM6 20q-.825 0-1.412-.587Q4 18.825 4 18v-2q0-.425.287-.713Q4.575 15 5 15t.713.287Q6 15.575 6 16v2h12v-2q0-.425.288-.713Q18.575 15 19 15t.712.287Q20 15.575 20 16v2q0 .825-.587 1.413Q18.825 20 18 20Z"/>
                        </svg>
                        <p>No downloads yet</p>
                    </div>
                ` : downloads.map(d => `
                    <div class="download-item">
                        <div class="download-item-header">
                            <div>
                                <h3 class="download-item-title">${escapeHtml(d.title)}</h3>
                                <p class="download-item-meta">
                                    ${d.type === 'series' ? `S${d.season}E${d.episode}` : 'Movie'} • 
                                    ${new Date(d.timestamp).toLocaleTimeString()}
                                </p>
                            </div>
                            <span class="download-status ${d.status}">${d.status}</span>
                        </div>
                        
                        ${d.status === 'processing' ? `
                            <div class="download-progress">
                                <div class="progress-bar-container">
                                    <div class="progress-bar-fill" style="width: ${d.progress}%"></div>
                                </div>
                                <p class="progress-text">${escapeHtml(d.statusText)}</p>
                            </div>
                        ` : ''}
                        
                       <div class="download-actions">
                            ${d.status === 'complete' ? `
                                <span class="download-complete-text">✓ Downloaded to your device</span>
                            ` : ''}
                            ${d.status === 'error' ? `
                                <button class="download-action-btn secondary" onclick="alert('Retry feature coming soon')">
                                    Retry
                                </button>
                            ` : ''}
                            <button class="download-action-btn secondary" onclick="downloadManager.remove('${d.id}')">
                                Remove
                            </button>
                        </div>
                    </div>
                `).join('')}
            </div>
        `;
    }
};

// ==========================================
// UTILITY FUNCTIONS
// ==========================================

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function showToast(message, type = 'info') {
    const toast = document.createElement('div');
    toast.className = `toast-notification ${type}`;
    toast.textContent = message;
    document.body.appendChild(toast);
    
    setTimeout(() => {
        toast.style.animation = 'slideIn 0.3s ease reverse';
        setTimeout(() => toast.remove(), 300);
    }, 3000);
}

function downloadFile(filename) {
    window.location.href = `${API_BASE}/api/download-file/${filename}`;
    showToast('Download started!', 'success');
}

// ==========================================
// CONTENT API FUNCTIONS
// ==========================================

async function loadTrending() {
    try {
        const response = await fetch(`${API_BASE}/api/trending`);
        const data = await response.json();
        renderContent(data.results, 'trendingGrid');
    } catch (error) {
        console.error('Error loading trending:', error);
    }
}

async function loadGenre(genre, gridId) {
    try {
        const response = await fetch(`${API_BASE}/api/genre/${genre}`);
        const data = await response.json();
        renderContent(data.results, gridId);
    } catch (error) {
        console.error(`Error loading ${genre}:`, error);
    }
}

async function searchContentAPI(query) {
    try {
        const response = await fetch(`${API_BASE}/api/search?q=${encodeURIComponent(query)}`);
        const data = await response.json();
        return data.results;
    } catch (error) {
        console.error('Error searching:', error);
        return [];
    }
}

function renderContent(items, gridId) {
    const grid = document.getElementById(gridId);
    if (!grid) return;
    
    grid.innerHTML = items.map(item => {
        const poster = item.Poster && item.Poster !== 'N/A' 
            ? item.Poster 
            : 'https://via.placeholder.com/180x270/2b2b29/faf9f5?text=No+Poster';
        
        return `
            <div class="content-card" onclick="goToPlayer('${item.imdbID}', '${item.Type}')">
                <img src="${poster}" alt="${escapeHtml(item.Title)}">
                <div class="content-card-info">
                    <h3>${escapeHtml(item.Title)}</h3>
                    <p>${item.Year}</p>
                </div>
            </div>
        `;
    }).join('');
}

function goToPlayer(imdbId, type) {
    window.location.href = `/player/${imdbId}?type=${type}`;
}

// ==========================================
// DOWNLOAD FUNCTIONS
// ==========================================

async function startDownload(imdbId, title, type, season = null, episode = null) {
    try {
        const response = await fetch(`${API_BASE}/api/download`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                imdb_id: imdbId,
                title: title,
                type: type,
                season: season,
                episode: episode
            })
        });
        
        const data = await response.json();
        
        if (data.download_id) {
            downloadManager.add(data.download_id, { title, type, season, episode });
            showToast('Download started! Check the download manager.', 'info');
        } else {
            showToast('Failed to start download', 'error');
        }
    } catch (error) {
        console.error('Download error:', error);
        showToast('Failed to start download', 'error');
    }
}

// ==========================================
// INITIALIZATION
// ==========================================

document.addEventListener('DOMContentLoaded', () => {
    downloadManager.init();
});