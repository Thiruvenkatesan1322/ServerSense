// NMON AI Chatbot - Simplified with Graph Support

let chatMessages = [];
let isTyping = false;

document.addEventListener('DOMContentLoaded', function() {
    document.getElementById('chat-form').addEventListener('submit', handleSubmit);
    document.getElementById('user-input').focus();
    document.getElementById('connection-status').textContent = 'Online';
});

async function handleSubmit(e) {
    e.preventDefault();
    const input = document.getElementById('user-input');
    const question = input.value.trim();
    if (!question || isTyping) return;
    input.value = '';
    addMessage(question, 'user');
    showTyping();
    await sendQuestion(question);
}

function addMessage(text, sender) {
    const messagesContainer = document.getElementById('chat-messages');
    const time = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    const messageDiv = document.createElement('div');
    messageDiv.className = `message ${sender}-message`;
    const avatar = sender === 'bot' ? '<i class="fas fa-robot"></i>' : '<i class="fas fa-user"></i>';
    const name = sender === 'bot' ? 'NMON AI Assistant' : 'You';
    messageDiv.innerHTML = `
        <div class="message-avatar ${sender}-avatar">${avatar}</div>
        <div class="message-content">
            <div class="message-header"><strong>${name}</strong><span class="message-time">${time}</span></div>
            <div class="message-text">${text.replace(/\n/g, '<br>')}</div>
        </div>`;
    messagesContainer.appendChild(messageDiv);
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
}

function showTyping() {
    isTyping = true;
    document.getElementById('typing-indicator').classList.add('active');
    document.getElementById('send-btn').disabled = true;
}

function hideTyping() {
    isTyping = false;
    document.getElementById('typing-indicator').classList.remove('active');
    document.getElementById('send-btn').disabled = false;
}

async function sendQuestion(question) {
    try {
        const response = await fetch('/api/chatbot/ask/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ question })
        });
        const data = await response.json();
        hideTyping();
        addMessage(data.answer || 'Error processing question.', 'bot');
        
        if (data.graph_data && data.graph_data.length > 0) {
            renderGraph(data.graph_data);
        }
    } catch (error) {
        hideTyping();
        addMessage('⚠️ Connection error. Please check the server.', 'bot');
    }
}

function renderGraph(graphData) {
    const container = document.getElementById('chat-messages');
    const chartDiv = document.createElement('div');
    chartDiv.style.cssText = 'background:white;padding:20px;margin:10px 0;border-radius:8px;';
    const canvas = document.createElement('canvas');
    chartDiv.appendChild(canvas);
    container.appendChild(chartDiv);
    container.scrollTop = container.scrollHeight;
    
    const colors = ['#3b82f6', '#10b981', '#f59e0b'];
    const datasets = graphData.map((m, i) => ({
        label: m.label,
        data: m.data.map(p => p.value),
        borderColor: colors[i],
        backgroundColor: colors[i] + '22',
        borderWidth: 2,
        tension: 0.3,
        fill: true
    }));
    
    const labels = graphData[0].data.map(p => {
        const d = new Date(p.time);
        return d.toLocaleDateString() + ' ' + d.toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'});
    });
    
    new Chart(canvas, {
        type: 'line',
        data: { labels, datasets },
        options: {
            responsive: true,
            plugins: {
                title: { display: true, text: 'Performance Trend' },
                legend: { position: 'top' }
            },
            scales: {
                y: { beginAtZero: true, max: 100 },
                x: { ticks: { maxRotation: 45, autoSkip: true, maxTicksLimit: 10 } }
            }
        }
    });
}

function askQuestion(q) {
    document.getElementById('user-input').value = q;
    document.getElementById('chat-form').dispatchEvent(new Event('submit'));
}

function clearChat() {
    if (confirm('Clear chat?')) {
        document.getElementById('chat-messages').innerHTML = `
            <div class="message bot-message">
                <div class="message-avatar bot-avatar"><i class="fas fa-robot"></i></div>
                <div class="message-content">
                    <div class="message-header"><strong>NMON AI Assistant</strong></div>
                    <div class="message-text">Chat cleared!</div>
                </div>
            </div>`;
    }
}
