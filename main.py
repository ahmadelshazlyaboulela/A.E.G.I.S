import os
import re
import time
import subprocess
import threading
from flask import Flask, render_template, jsonify, request
import psutil
import serial

app = Flask(__name__)

# --- Core Configuration ---
LOG_FILE = "/var/log/secure"
MAX_ATTEMPTS = 5
BLOCKED_IPS = {}
STATUS = {
    "total_attacks": 0, 
    "blocked_count": 0, 
    "last_ip": "NONE", 
    "nmap_data": "Waiting...",
    "recent_logs": [] # Buffer for live terminal logs
}

# --- Arduino Setup ---
try:
    ser = serial.Serial('/dev/ttyACM0', 9600, timeout=1)
except Exception as e:
    ser = None
    print(f"Warning: Arduino not connected or wrong port. Details: {e}")

# --- Active Defense (Firewall Logic) ---
def block_ip(ip):
    try:
        subprocess.run(['sudo', 'firewall-cmd', '--add-rich-rule', f'rule family="ipv4" source address="{ip}" reject'], check=True)
        subprocess.run(['sudo', 'firewall-cmd', '--runtime-to-permanent'], check=True)
        
        STATUS["blocked_count"] += 1
        STATUS["last_ip"] = ip
        
        if ser:
            ser.write(b'R')
            
        threading.Thread(target=run_nmap, args=(ip,)).start()
        
    except Exception as e:
        print(f"Error blocking IP: {e}")

# --- Counter-Intelligence (Nmap) ---
def run_nmap(ip):
    STATUS["nmap_data"] = f"Tracing attacker at {ip}...\n"
    try:
        result = subprocess.check_output(['nmap', '-F', '-O', ip]).decode('utf-8')
        STATUS["nmap_data"] = result
    except:
        STATUS["nmap_data"] = "Failed to profile attacker (Target may be down or stealthy)."

# --- Log Monitor (Threaded) ---
def monitor_logs():
    print("A.E.G.I.S Security Monitor Started...")
    
    # Pre-load last 5 logs so the dashboard isn't empty on start
    try:
        initial_logs = subprocess.check_output(['tail', '-n', '5', LOG_FILE]).decode('utf-8')
        STATUS["recent_logs"] = [line for line in initial_logs.split('\n') if line.strip()]
    except:
        STATUS["recent_logs"] = ["System initializing... waiting for logs."]

    # Real-time tailing
    with open(LOG_FILE, "r") as f:
        f.seek(0, 2)
        while True:
            line = f.readline()
            if not line:
                time.sleep(0.1)
                continue
            
            clean_line = line.strip()
            if clean_line:
                # Update the log buffer (Keep last 10 lines)
                STATUS["recent_logs"].append(clean_line)
                if len(STATUS["recent_logs"]) > 10:
                    STATUS["recent_logs"].pop(0)

                # Attack Detection Logic
                if "Failed password" in clean_line:
                    ip_match = re.search(r'from (\d+\.\d+\.\d+\.\d+)', clean_line)
                    if ip_match:
                        ip = ip_match.group(1)
                        STATUS["total_attacks"] += 1
                        BLOCKED_IPS[ip] = BLOCKED_IPS.get(ip, 0) + 1
                        
                        print(f"Alert: Failed attempt from {ip} ({BLOCKED_IPS[ip]}/{MAX_ATTEMPTS})")
                        
                        if BLOCKED_IPS[ip] >= MAX_ATTEMPTS:
                            print(f"CRITICAL: Blocking {ip} now!")
                            block_ip(ip)

# --- Flask API for Dashboard ---
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/stats')
def get_stats():
    try:
        cpu = psutil.cpu_percent()
        ram = psutil.virtual_memory().percent
    except:
        cpu = 0
        ram = 0

    return jsonify({
        "cpu": cpu,
        "ram": ram,
        "total_attacks": STATUS["total_attacks"],
        "blocked_count": STATUS["blocked_count"],
        "last_ip": STATUS["last_ip"],
        "nmap_data": STATUS["nmap_data"],
        "logs": STATUS["recent_logs"] # Integrated logs here
    })

# === التعديل الجديد: مسار إيقاف الإنذار ===
@app.route('/api/disarm', methods=['POST'])
def disarm_system():
    if ser:
        ser.write(b'S') # ابعت إشارة الإيقاف (S) للأردوينو
        
    # بنصفر عداد البلوكات مؤقتاً عشان الشاشة تقرأ إن مفيش خطر وترجع خضراء
    STATUS["blocked_count"] = 0 
    
    return jsonify({"status": "success"})
# ============================================

if __name__ == '__main__':
    # Start monitor in a daemon thread
    threading.Thread(target=monitor_logs, daemon=True).start()
    app.run(host='0.0.0.0', port=5000, debug=False)