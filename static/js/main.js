// NCSC College Website - Main JavaScript

document.addEventListener('DOMContentLoaded', function() {
    // Navbar scroll effect
    const navbar = document.querySelector('.navbar');
    if (navbar) {
        window.addEventListener('scroll', function() {
            if (window.scrollY > 50) {
                navbar.classList.add('scrolled');
            } else {
                navbar.classList.remove('scrolled');
            }
        });
    }
    
    // Smooth scroll for anchor links
    document.querySelectorAll('a[href^="#"]').forEach(anchor => {
        anchor.addEventListener('click', function(e) {
            const target = document.querySelector(this.getAttribute('href'));
            if (target) {
                e.preventDefault();
                target.scrollIntoView({ behavior: 'smooth', block: 'start' });
            }
        });
    });
    
    // Fade-in-up animation on scroll
    const observer = new IntersectionObserver((entries) => {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                entry.target.classList.add('visible');
                entry.target.style.opacity = '1';
                entry.target.style.transform = 'translateY(0)';
            }
        });
    }, { threshold: 0.1 });
    
    document.querySelectorAll('.animate-on-scroll').forEach(el => {
        el.style.opacity = '0';
        el.style.transform = 'translateY(30px)';
        el.style.transition = 'all 0.6s ease';
        observer.observe(el);
    });
    
    // Auto-dismiss flash alerts only (keep page callouts & quiz results intact)
    setTimeout(() => {
        document.querySelectorAll('.flash-container .alert').forEach(alert => {
            const bsAlert = bootstrap.Alert.getOrCreateInstance(alert);
            if (bsAlert) bsAlert.close();
        });
    }, 5000);
    
    // Contact form AJAX submission
    const contactForm = document.getElementById('contactForm');
    if (contactForm) {
        contactForm.addEventListener('submit', async function(e) {
            e.preventDefault();
            const btn = this.querySelector('[type=submit]');
            const originalText = btn.innerHTML;
            btn.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>Sending...';
            btn.disabled = true;
            
            const formData = {
                name: this.querySelector('[name=name]').value,
                email: this.querySelector('[name=email]').value,
                phone: this.querySelector('[name=phone]').value,
                course_interest: this.querySelector('[name=course_interest]').value,
                message: this.querySelector('[name=message]').value
            };
            
            try {
                const response = await fetch('/contact', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(formData)
                });
                const data = await response.json();
                
                const msgDiv = document.getElementById('formMessage');
                if (data.success) {
                    msgDiv.innerHTML = `<div class="alert alert-success"><i class="fas fa-check-circle me-2"></i>${data.message}</div>`;
                    contactForm.reset();
                } else {
                    msgDiv.innerHTML = `<div class="alert alert-danger"><i class="fas fa-exclamation-circle me-2"></i>${data.error || 'Something went wrong.'}</div>`;
                }
            } catch (err) {
                document.getElementById('formMessage').innerHTML = `<div class="alert alert-danger">Network error. Please try again.</div>`;
            } finally {
                btn.innerHTML = originalText;
                btn.disabled = false;
            }
        });
    }
    
    // Admin document upload
    const uploadForm = document.getElementById('uploadForm');
    if (uploadForm) {
        setupAdminUpload();
    }
    
    // Document delete
    document.querySelectorAll('.delete-doc-btn').forEach(btn => {
        btn.addEventListener('click', async function() {
            const docId = this.dataset.id;
            if (!confirm('Delete this document? This will remove all associated knowledge.')) return;
            
            try {
                const response = await fetch(`/admin/documents/${docId}`, {
                    method: 'DELETE',
                    headers: { 'X-CSRFToken': document.querySelector('meta[name=csrf-token]')?.content || '' }
                });
                const data = await response.json();
                if (data.success) {
                    this.closest('tr, .doc-card').remove();
                    showToast('Document deleted successfully', 'success');
                }
            } catch (err) {
                showToast('Error deleting document', 'danger');
            }
        });
    });
    
    // Announcement form
    const announcementForm = document.getElementById('announcementForm');
    if (announcementForm) {
        announcementForm.addEventListener('submit', async function(e) {
            e.preventDefault();
            const data = {
                title: this.querySelector('[name=title]').value,
                content: this.querySelector('[name=content]').value,
                category: this.querySelector('[name=category]').value
            };
            try {
                const resp = await fetch('/admin/announcements', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(data)
                });
                const result = await resp.json();
                if (result.success) {
                    showToast('Announcement created!', 'success');
                    setTimeout(() => location.reload(), 1000);
                }
            } catch(err) {
                showToast('Error creating announcement', 'danger');
            }
        });
    }
    
    // Mark enquiry as read
    document.querySelectorAll('.mark-read-btn').forEach(btn => {
        btn.addEventListener('click', async function() {
            const id = this.dataset.id;
            try {
                await fetch(`/admin/enquiries/${id}/read`, { method: 'POST' });
                this.closest('tr').querySelector('.status-badge').textContent = 'Read';
                this.closest('tr').querySelector('.status-badge').className = 'badge bg-secondary status-badge';
                this.remove();
            } catch(err) {}
        });
    });
    
    // Delete announcement
    document.querySelectorAll('.delete-ann-btn').forEach(btn => {
        btn.addEventListener('click', async function() {
            if (!confirm('Delete this announcement?')) return;
            const id = this.dataset.id;
            try {
                const resp = await fetch(`/admin/announcements/${id}`, { method: 'DELETE' });
                if ((await resp.json()).success) {
                    this.closest('.announcement-item, tr').remove();
                }
            } catch(err) {}
        });
    });
});

function setupAdminUpload() {
    const uploadArea = document.querySelector('.upload-area');
    const fileInput = document.getElementById('fileInput');
    const uploadForm = document.getElementById('uploadForm');
    
    if (!uploadArea || !fileInput) return;
    
    uploadArea.addEventListener('click', () => fileInput.click());
    uploadArea.addEventListener('dragover', e => { e.preventDefault(); uploadArea.classList.add('dragover'); });
    uploadArea.addEventListener('dragleave', () => uploadArea.classList.remove('dragover'));
    uploadArea.addEventListener('drop', e => {
        e.preventDefault();
        uploadArea.classList.remove('dragover');
        fileInput.files = e.dataTransfer.files;
        updateFileName(fileInput.files[0]);
    });
    
    fileInput.addEventListener('change', function() {
        if (this.files[0]) updateFileName(this.files[0]);
    });
    
    function updateFileName(file) {
        const nameEl = document.getElementById('selectedFileName');
        if (nameEl) nameEl.textContent = `Selected: ${file.name}`;
    }
    
    uploadForm.addEventListener('submit', async function(e) {
        e.preventDefault();
        if (!fileInput.files[0]) { showToast('Please select a file', 'warning'); return; }
        
        const formData = new FormData();
        formData.append('file', fileInput.files[0]);
        
        const btn = this.querySelector('[type=submit]');
        const progressEl = document.getElementById('uploadProgress');
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>Processing...';
        if (progressEl) progressEl.style.display = 'block';
        
        try {
            const response = await fetch('/admin/upload', { method: 'POST', body: formData });
            const data = await response.json();
            if (data.success) {
                showToast(data.message, 'success');
                setTimeout(() => location.reload(), 1500);
            } else {
                showToast(data.error || 'Upload failed', 'danger');
            }
        } catch(err) {
            showToast('Upload error: ' + err.message, 'danger');
        } finally {
            btn.disabled = false;
            btn.innerHTML = '<i class="fas fa-upload me-2"></i>Upload & Process';
            if (progressEl) progressEl.style.display = 'none';
        }
    });
}

function showToast(message, type = 'info') {
    const toastContainer = document.getElementById('toastContainer') || createToastContainer();
    const toast = document.createElement('div');
    toast.className = `alert alert-${type} alert-dismissible fade show position-relative mb-2`;
    toast.style.minWidth = '280px';
    toast.innerHTML = `${message}<button type="button" class="btn-close" data-bs-dismiss="alert"></button>`;
    toastContainer.appendChild(toast);
    setTimeout(() => { if (toast.parentNode) toast.remove(); }, 4000);
}

function createToastContainer() {
    const container = document.createElement('div');
    container.id = 'toastContainer';
    container.style.cssText = 'position:fixed;top:80px;right:20px;z-index:9999;';
    document.body.appendChild(container);
    return container;
}
