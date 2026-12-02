// NCSC AI Assistant Chat Interface

class NCSSChatbot {
    constructor() {
        this.chatContainer = document.getElementById('chatMessages');
        this.chatInput = document.getElementById('chatInput');
        this.sendBtn = document.getElementById('sendBtn');
        this.clearBtn = document.getElementById('clearBtn');
        this.isLoading = false;
        
        this.init();
    }
    
    init() {
        if (this.sendBtn) {
            this.sendBtn.addEventListener('click', () => this.sendMessage());
        }
        if (this.chatInput) {
            this.chatInput.addEventListener('keydown', (e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    this.sendMessage();
                }
            });
            // Auto-resize textarea
            this.chatInput.addEventListener('input', function() {
                this.style.height = 'auto';
                this.style.height = Math.min(this.scrollHeight, 120) + 'px';
            });
        }
        if (this.clearBtn) {
            this.clearBtn.addEventListener('click', () => this.clearChat());
        }
        
        // Suggested questions
        document.querySelectorAll('.suggested-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                this.chatInput.value = btn.textContent.trim();
                this.sendMessage();
            });
        });
        
        this.scrollToBottom();
    }
    
    async sendMessage() {
        const message = this.chatInput.value.trim();
        if (!message || this.isLoading) return;
        
        this.chatInput.value = '';
        this.chatInput.style.height = 'auto';
        this.isLoading = true;
        this.sendBtn.disabled = true;
        
        // Add user message
        this.addMessage('user', message);
        
        // Add typing indicator
        const typingId = this.addTypingIndicator();
        this.scrollToBottom();
        
        try {
            const response = await fetch('/ai/chat', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ message: message })
            });
            
            const data = await response.json();
            this.removeTypingIndicator(typingId);
            
            if (response.ok && data.response) {
                this.addMessage('assistant', data.response, data.sources || []);
            } else {
                const errorMsg = data.error || 'Sorry, something went wrong. Please try again.';
                this.addMessage('assistant', '⚠️ ' + errorMsg, []);
            }
        } catch (err) {
            this.removeTypingIndicator(typingId);
            this.addMessage('assistant', '⚠️ Network error. Please check your connection and try again.', []);
        } finally {
            this.isLoading = false;
            this.sendBtn.disabled = false;
            this.scrollToBottom();
        }
    }
    
    addMessage(role, content, sources = []) {
        const messageEl = document.createElement('div');
        messageEl.className = `chat-message ${role}`;
        
        const avatar = role === 'user' ? '👤' : '🤖';
        const sourcesHtml = sources && sources.length > 0 ? `
            <div class="sources-section mt-2 d-flex flex-wrap gap-1">
                <small class="text-muted me-1 align-self-center"><i class="fas fa-link me-1"></i>Sources:</small>
                ${sources.map(s => {
                    const isWeb = Boolean(s.url && (s.url.startsWith('http://') || s.url.startsWith('https://')));
                    const url = s.url || '#';
                    const icon = isWeb ? 'fas fa-external-link-alt text-info' : 'fas fa-file-pdf text-danger';
                    const label = s.name || s.source || (isWeb ? 'Web Source' : 'Document');
                    return `<a href="${url}" target="_blank" rel="noopener noreferrer" class="source-chip" style="cursor:pointer;text-decoration:none;display:inline-flex;align-items:center;" title="${url}">
                        <i class="${icon} me-1"></i>${label}
                    </a>`;
                }).join('')}
            </div>
        ` : '';
        
        // Convert markdown formatting (with table and list support)
        let formattedContent = content;
        if (window.marked && typeof marked.parse === 'function') {
            try {
                formattedContent = marked.parse(content, { gfm: true, breaks: true });
            } catch(e) {
                formattedContent = content.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>').replace(/\*(.*?)\*/g, '<em>$1</em>').replace(/\n/g, '<br>');
            }
        } else {
            formattedContent = content.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>').replace(/\*(.*?)\*/g, '<em>$1</em>').replace(/\n/g, '<br>');
        }
        
        messageEl.innerHTML = `
            <div class="message-avatar ${role}">${avatar}</div>
            <div style="flex:1;">
                <div class="message-bubble">${formattedContent}</div>
                ${sourcesHtml}
            </div>
        `;
        
        this.chatContainer.appendChild(messageEl);
        return messageEl;
    }
    
    addTypingIndicator() {
        const id = 'typing-' + Date.now();
        const el = document.createElement('div');
        el.id = id;
        el.className = 'chat-message assistant';
        el.innerHTML = `
            <div class="message-avatar assistant">🤖</div>
            <div class="message-bubble typing-indicator">
                <div class="typing-dot"></div>
                <div class="typing-dot"></div>
                <div class="typing-dot"></div>
            </div>
        `;
        this.chatContainer.appendChild(el);
        return id;
    }
    
    removeTypingIndicator(id) {
        const el = document.getElementById(id);
        if (el) el.remove();
    }
    
    scrollToBottom() {
        if (this.chatContainer) {
            this.chatContainer.scrollTop = this.chatContainer.scrollHeight;
        }
    }
    
    async clearChat() {
        if (!confirm('Clear the chat history?')) return;
        try {
            await fetch('/ai/clear', { method: 'POST' });
            this.chatContainer.innerHTML = '';
            const welcome = document.createElement('div');
            welcome.className = 'chat-message assistant';
            welcome.innerHTML = `
                <div class="message-avatar assistant">🤖</div>
                <div class="message-bubble">
                    Hello! I'm the NCSC AI Assistant. How can I help you today? You can ask me about courses, admissions, faculty, facilities, and more!
                </div>
            `;
            this.chatContainer.appendChild(welcome);
        } catch(err) {
            console.error('Clear chat error:', err);
        }
    }
}

document.addEventListener('DOMContentLoaded', function() {
    if (document.getElementById('chatMessages')) {
        new NCSSChatbot();
    }
});
