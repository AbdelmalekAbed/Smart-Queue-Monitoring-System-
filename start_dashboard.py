#!/usr/bin/env python3
"""
Simple HTTP Server for Queue Monitoring Dashboard
Serves the dashboard with real-time data from CSV files
"""

import http.server
import socketserver
import os
import webbrowser
import time
from threading import Timer

PORT = 8000
DIRECTORY = os.path.dirname(os.path.abspath(__file__))

class MyHTTPRequestHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=DIRECTORY, **kwargs)
    
    def end_headers(self):
        # Add CORS headers to allow file access
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET')
        self.send_header('Cache-Control', 'no-store, no-cache, must-revalidate')
        super().end_headers()

def open_browser():
    """Open browser after a short delay"""
    time.sleep(1.5)
    webbrowser.open(f'http://localhost:{PORT}/dashboard_clean.html')

if __name__ == "__main__":
    os.chdir(DIRECTORY)
    
    print("=" * 70)
    print("🚀 Queue Monitoring Dashboard Server")
    print("=" * 70)
    print(f"📁 Serving from: {DIRECTORY}")
    print(f"🌐 Server running at: http://localhost:{PORT}/")
    print(f"📊 Dashboard URL: http://localhost:{PORT}/dashboard_clean.html")
    print("=" * 70)
    print("✅ Server started successfully!")
    print("💡 Press Ctrl+C to stop the server")
    print("=" * 70)
    print()
    
    # Open browser automatically
    Timer(1.5, open_browser).start()
    
    with socketserver.TCPServer(("", PORT), MyHTTPRequestHandler) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n" + "=" * 70)
            print("🛑 Server stopped by user")
            print("=" * 70)
            httpd.shutdown()
