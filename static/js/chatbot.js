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
    chartDiv.style.cssText = 'background:white;padding:20px;margin:10px 0;border-radius:8px;box-shadow:0 2px 8px rgba(0,0,0,0.1);';
    chartDiv.style.height = '400px';
    chartDiv.id = 'chart-' + Date.now();
    container.appendChild(chartDiv);
    container.scrollTop = container.scrollHeight;
    
    // Initialize ECharts
    const chart = echarts.init(chartDiv);
    
    // Prepare data
    const timeData = graphData[0].data.map(p => {
        const d = new Date(p.time);
        return d.toLocaleString('en-US', {month:'short', day:'numeric', hour:'2-digit', minute:'2-digit'});
    });
    
    const colors = ['#3b82f6', '#10b981', '#f59e0b', '#ef4444', '#8b5cf6'];
    const series = graphData.map((m, i) => ({
        name: m.label,
        type: 'line',
        smooth: true,
        symbol: 'circle',
        symbolSize: 6,
        lineStyle: { width: 3 },
        areaStyle: { opacity: 0.2 },
        data: m.data.map(p => p.value),
        itemStyle: { color: colors[i] }
    }));
    
    const option = {
        title: {
            text: 'Performance Trend Analysis',
            left: 'center',
            textStyle: { fontSize: 18, fontWeight: 'bold', color: '#1f2937' }
        },
        tooltip: {
            trigger: 'axis',
            axisPointer: { type: 'cross' },
            backgroundColor: 'rgba(255, 255, 255, 0.95)',
            borderColor: '#e5e7eb',
            borderWidth: 1,
            textStyle: { color: '#374151' },
            formatter: function(params) {
                let result = params[0].axisValue + '<br/>';
                params.forEach(param => {
                    result += `<span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:${param.color};margin-right:5px;"></span>`;
                    result += `${param.seriesName}: <strong>${param.value.toFixed(2)}%</strong><br/>`;
                });
                return result;
            }
        },
        legend: {
            data: graphData.map(m => m.label),
            top: 35,
            textStyle: { fontSize: 12 }
        },
        grid: {
            left: '3%',
            right: '4%',
            bottom: '15%',
            top: '20%',
            containLabel: true
        },
        xAxis: {
            type: 'category',
            boundaryGap: false,
            data: timeData,
            axisLabel: { rotate: 45, fontSize: 11 },
            axisLine: { lineStyle: { color: '#d1d5db' } }
        },
        yAxis: {
            type: 'value',
            name: 'Usage (%)',
            min: 0,
            max: 100,
            axisLabel: { formatter: '{value}%' },
            axisLine: { lineStyle: { color: '#d1d5db' } },
            splitLine: { lineStyle: { color: '#f3f4f6' } }
        },
        series: series,
        dataZoom: [
            { type: 'inside', start: 0, end: 100 },
            { start: 0, end: 100, height: 20, bottom: 30 }
        ],
        toolbox: {
            feature: {
                dataZoom: { yAxisIndex: 'none' },
                restore: {},
                saveAsImage: { title: 'Save' }
            },
            right: 20
        }
    };
    
    chart.setOption(option);
    
    // Responsive resize
    window.addEventListener('resize', () => chart.resize());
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
