import re

# Read the file
with open('nmon_monitor/views.py', 'r', encoding='utf-8') as f:
    content = f.read()

# Define emoji replacements in print statements
emoji_map = {
    '🔍': '',
    '📊': '',
    '✅': '',
    '❌': '',
    '🖥️': '',
    '💾': '',
    '💿': '',
    '🌐': '',
    '⏰': '',
    '🎯': '',
    '🤖': '',
    '📝': '',
    '💬': '',
    '📅': '',
    '🔧': '',
    '⚠️': '',
    '🔥': '',
    '🚀': '',
}

# Remove emojis from print statements only
for emoji, replacement in emoji_map.items():
    # Pattern: print(f"{emoji} [
    content = content.replace(f'print(f"{emoji} [', f'print(f"[')
    # Pattern: print(f"{emoji}[
    content = content.replace(f'print(f"{emoji}[', f'print(f"[')

# Also remove emojis from data_summary section headers (not in print statements)
content = content.replace('data_summary += f"🖥️  ', 'data_summary += f"')
content = content.replace('data_summary += f"💾 ', 'data_summary += f"')
content = content.replace('data_summary += f"💿 ', 'data_summary += f"')
content = content.replace('data_summary += f"🌐 ', 'data_summary += f"')

# Write back
with open('nmon_monitor/views.py', 'w', encoding='utf-8') as f:
    f.write(content)

print("Emojis removed successfully from views.py")
