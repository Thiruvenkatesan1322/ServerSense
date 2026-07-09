import subprocess
import sys

def check_ollama():
    """Check if Ollama is installed and running."""
    print("Checking Ollama setup...\n")
    
    # Check if ollama is installed
    try:
        result = subprocess.run(['ollama', '--version'], 
                              capture_output=True, text=True, timeout=5)
        if result.returncode == 0:
            print(f"✓ Ollama is installed: {result.stdout.strip()}")
        else:
            print("✗ Ollama is not installed")
            print("  Download from: https://ollama.ai")
            return False
    except FileNotFoundError:
        print("✗ Ollama is not installed")
        print("  Download from: https://ollama.ai")
        return False
    except Exception as e:
        print(f"✗ Error checking Ollama: {e}")
        return False
    
    # Check if gemma model is available
    try:
        result = subprocess.run(['ollama', 'list'], 
                              capture_output=True, text=True, timeout=5)
        if 'gemma' in result.stdout.lower():
            print("✓ Gemma model is installed")
        else:
            print("✗ Gemma model not found")
            print("  Run: ollama pull gemma")
            return False
    except Exception as e:
        print(f"✗ Error checking models: {e}")
        return False
    
    # Check if ollama service is running
    try:
        result = subprocess.run(['ollama', 'ps'], 
                              capture_output=True, text=True, timeout=5)
        print("✓ Ollama service is running")
    except Exception as e:
        print("⚠ Ollama service might not be running")
        print("  Run in another terminal: ollama serve")
    
    print("\n✓ Ollama setup looks good!")
    print("\nYou can now run: python nmon_chatbot.py")
    return True

if __name__ == "__main__":
    check_ollama()
