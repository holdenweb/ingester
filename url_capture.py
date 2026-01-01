import subprocess

def get_chrome_url():
    # AppleScript command to get the URL of the active tab
    # We use 'quoted form' to handle any special characters in the URL
    ascript = '''
    if application "Google Chrome" is running then
        tell application "Google Chrome"
            if (count of windows) > 0 then
                return URL of active tab of front window
            else
                return "No windows open"
            end if
        end tell
    else
        return "Chrome is not running"
    end if
    '''
    
    try:
        # Run the script using the 'osascript' command line tool
        proc = subprocess.run(
            ['osascript', '-e', ascript], 
            capture_output=True, 
            text=True, 
            check=True
        )
        return proc.stdout.strip()
    except subprocess.CalledProcessError as e:
        return f"Error: {e}"

# Usage
current_url = get_chrome_url()
print(f"Active Chrome URL: {current_url}")