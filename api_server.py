"""
Flask API Server for Queue Monitoring System
Connects backend (queue_analyzer.py) with frontend (dashboard)
Provides real-time data streaming and analysis results
"""

from flask import Flask, jsonify, request, send_from_directory, Response
from flask_cors import CORS
from flask_socketio import SocketIO, emit
import os
import json
import csv
import threading
import subprocess
import time
from pathlib import Path
from datetime import datetime

app = Flask(__name__)
CORS(app)  # Enable CORS for all routes
socketio = SocketIO(app, cors_allowed_origins="*")

# Configuration
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RESULTS_DIR = os.path.join(BASE_DIR, 'results')
TEST_DIR = os.path.join(BASE_DIR, 'test')

# Global state
current_analysis = {
    'running': False,
    'video_name': None,
    'progress': 0,
    'current_frame': 0,
    'total_frames': 0,
    'output_dir': None
}

analysis_results = {}


# ============================================================================
# ROUTES - Serve Static Files
# ============================================================================

@app.route('/')
def index():
    """Serve the dashboard"""
    return send_from_directory(BASE_DIR, 'dashboard_clean.html')

@app.route('/dashboard')
def dashboard():
    """Serve the dashboard"""
    return send_from_directory(BASE_DIR, 'dashboard_clean.html')

@app.route('/test/<path:filename>')
def serve_test_video(filename):
    """Serve test videos"""
    return send_from_directory(TEST_DIR, filename)

@app.route('/results/<path:filename>')
def serve_results(filename):
    """Serve analysis results"""
    return send_from_directory(RESULTS_DIR, filename)


# ============================================================================
# API ENDPOINTS - Analysis Control
# ============================================================================

@app.route('/api/videos', methods=['GET'])
def list_videos():
    """List available videos for analysis"""
    try:
        videos = []
        test_path = Path(TEST_DIR)
        
        for video_file in test_path.glob('*.mp4'):
            stat = video_file.stat()
            videos.append({
                'name': video_file.name,
                'path': f'test/{video_file.name}',
                'size': stat.st_size,
                'size_mb': round(stat.st_size / (1024 * 1024), 2),
                'modified': datetime.fromtimestamp(stat.st_mtime).isoformat()
            })
        
        return jsonify({
            'success': True,
            'count': len(videos),
            'videos': videos
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/api/analyze', methods=['POST'])
def start_analysis():
    """Start video analysis"""
    try:
        data = request.json
        video_path = data.get('video_path')
        
        if not video_path:
            return jsonify({
                'success': False,
                'error': 'video_path is required'
            }), 400
        
        if current_analysis['running']:
            return jsonify({
                'success': False,
                'error': 'An analysis is already running'
            }), 409
        
        # Start analysis in background thread
        video_name = os.path.basename(video_path).replace('.mp4', '')
        thread = threading.Thread(
            target=run_analysis,
            args=(video_path, video_name)
        )
        thread.daemon = True
        thread.start()
        
        return jsonify({
            'success': True,
            'message': 'Analysis started',
            'video_name': video_name
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/api/status', methods=['GET'])
def get_status():
    """Get current analysis status"""
    return jsonify({
        'success': True,
        'status': current_analysis
    })

@app.route('/api/stop', methods=['POST'])
def stop_analysis():
    """Stop current analysis"""
    try:
        if not current_analysis['running']:
            return jsonify({
                'success': False,
                'error': 'No analysis is running'
            }), 400
        
        # In a real implementation, you'd send a signal to stop the process
        current_analysis['running'] = False
        
        return jsonify({
            'success': True,
            'message': 'Analysis stopped'
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# ============================================================================
# API ENDPOINTS - Data Retrieval
# ============================================================================

@app.route('/api/results/<video_name>', methods=['GET'])
def get_results(video_name):
    """Get analysis results for a video"""
    try:
        results_path = os.path.join(RESULTS_DIR, f'{video_name}_analysis')
        
        if not os.path.exists(results_path):
            return jsonify({
                'success': False,
                'error': 'Results not found'
            }), 404
        
        # Read summary
        summary_file = os.path.join(results_path, 'summary.txt')
        summary = ''
        if os.path.exists(summary_file):
            with open(summary_file, 'r') as f:
                summary = f.read()
        
        # Read alerts
        alerts_file = os.path.join(results_path, 'alerts.json')
        alerts = []
        if os.path.exists(alerts_file):
            with open(alerts_file, 'r') as f:
                alerts_data = json.load(f)
                alerts = alerts_data.get('alerts', [])
        
        # Read CSV stats (last 100 frames)
        csv_file = os.path.join(results_path, 'queue_statistics.csv')
        stats = []
        if os.path.exists(csv_file):
            with open(csv_file, 'r') as f:
                reader = csv.DictReader(f)
                all_stats = list(reader)
                stats = all_stats[-100:]  # Last 100 frames
        
        return jsonify({
            'success': True,
            'video_name': video_name,
            'results_path': f'results/{video_name}_analysis',
            'summary': summary,
            'alerts': alerts,
            'stats': stats,
            'files': {
                'video': f'results/{video_name}_analysis/output_video.mp4',
                'csv': f'results/{video_name}_analysis/queue_statistics.csv',
                'summary': f'results/{video_name}_analysis/summary.txt',
                'alerts': f'results/{video_name}_analysis/alerts.json'
            }
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/api/stats/<video_name>', methods=['GET'])
def get_stats(video_name):
    """Get CSV statistics for a video"""
    try:
        csv_file = os.path.join(RESULTS_DIR, f'{video_name}_analysis', 'queue_statistics.csv')
        
        if not os.path.exists(csv_file):
            return jsonify({
                'success': False,
                'error': 'Statistics not found'
            }), 404
        
        stats = []
        with open(csv_file, 'r') as f:
            reader = csv.DictReader(f)
            for row in reader:
                # Convert numeric fields
                stats.append({
                    'frame': int(row['frame']),
                    'time_sec': float(row['time_sec']),
                    'total_people': int(row['total_people']),
                    'customers': int(row['customers']),
                    'workers': int(row['workers']),
                    'in_queue': int(row['in_queue']),
                    'at_cashdesk': int(row['at_cashdesk']),
                    'completed_customers': int(row['completed_customers']),
                    'avg_wait_time': float(row['avg_wait_time']),
                    'max_wait_time': float(row['max_wait_time']),
                    'min_wait_time': float(row['min_wait_time'])
                })
        
        return jsonify({
            'success': True,
            'video_name': video_name,
            'total_frames': len(stats),
            'stats': stats
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/api/alerts/<video_name>', methods=['GET'])
def get_alerts(video_name):
    """Get alerts for a video"""
    try:
        alerts_file = os.path.join(RESULTS_DIR, f'{video_name}_analysis', 'alerts.json')
        
        if not os.path.exists(alerts_file):
            # Return empty alerts if file doesn't exist
            return jsonify({
                'success': True,
                'video_name': video_name,
                'total_alerts': 0,
                'alerts': []
            })
        
        with open(alerts_file, 'r') as f:
            alerts_data = json.load(f)
        
        return jsonify({
            'success': True,
            'video_name': video_name,
            'total_alerts': alerts_data.get('total_alerts', 0),
            'threshold_seconds': alerts_data.get('threshold_seconds', 120),
            'alerts': alerts_data.get('alerts', [])
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# ============================================================================
# API ENDPOINTS - Real-time Streaming
# ============================================================================

@app.route('/api/stream/<video_name>')
def stream_stats(video_name):
    """Stream statistics in real-time (Server-Sent Events)"""
    def generate():
        csv_file = os.path.join(RESULTS_DIR, f'{video_name}_analysis', 'queue_statistics.csv')
        
        if not os.path.exists(csv_file):
            yield f"data: {json.dumps({'error': 'File not found'})}\n\n"
            return
        
        with open(csv_file, 'r') as f:
            reader = csv.DictReader(f)
            for row in reader:
                data = {
                    'frame': int(row['frame']),
                    'time_sec': float(row['time_sec']),
                    'in_queue': int(row['in_queue']),
                    'at_cashdesk': int(row['at_cashdesk']),
                    'avg_wait_time': float(row['avg_wait_time'])
                }
                yield f"data: {json.dumps(data)}\n\n"
                time.sleep(0.033)  # ~30 FPS
    
    return Response(generate(), mimetype='text/event-stream')


# ============================================================================
# WebSocket Events
# ============================================================================

@socketio.on('connect')
def handle_connect():
    """Handle client connection"""
    print(f'Client connected: {request.sid}')
    emit('connected', {'message': 'Connected to Queue Monitoring Server'})

@socketio.on('disconnect')
def handle_disconnect():
    """Handle client disconnection"""
    print(f'Client disconnected: {request.sid}')

@socketio.on('request_update')
def handle_update_request(data):
    """Handle request for data update"""
    video_name = data.get('video_name')
    if video_name:
        # Send current stats
        emit('data_update', get_current_stats(video_name))


# ============================================================================
# Background Analysis Runner
# ============================================================================

def run_analysis(video_path, video_name):
    """Run queue analyzer in background"""
    global current_analysis, analysis_results
    
    try:
        current_analysis['running'] = True
        current_analysis['video_name'] = video_name
        current_analysis['progress'] = 0
        
        # Build command
        cmd = [
            'python3',
            'queue_analyzer.py',
            video_path,
            '--skip-drawing'
        ]
        
        # Check if zones file exists
        zones_file = 'zones_temp.json'
        if os.path.exists(zones_file):
            cmd.extend(['--zones-file', zones_file])
        
        # Run analysis
        print(f"Starting analysis: {' '.join(cmd)}")
        
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1
        )
        
        # Stream output
        for line in process.stdout:
            print(line.strip())
            
            # Emit progress updates via WebSocket
            if 'Progrès:' in line:
                try:
                    # Parse progress from output
                    parts = line.split('/')
                    if len(parts) >= 2:
                        current = int(parts[0].split(':')[-1].strip())
                        total = int(parts[1].split('(')[0].strip())
                        progress = int((current / total) * 100)
                        
                        current_analysis['current_frame'] = current
                        current_analysis['total_frames'] = total
                        current_analysis['progress'] = progress
                        
                        socketio.emit('analysis_progress', {
                            'video_name': video_name,
                            'progress': progress,
                            'current_frame': current,
                            'total_frames': total
                        })
                except:
                    pass
        
        process.wait()
        
        # Analysis complete
        current_analysis['running'] = False
        current_analysis['progress'] = 100
        
        output_dir = f'results/{video_name}_analysis'
        current_analysis['output_dir'] = output_dir
        
        # Load results
        results = load_analysis_results(video_name)
        analysis_results[video_name] = results
        
        # Notify completion
        socketio.emit('analysis_complete', {
            'video_name': video_name,
            'output_dir': output_dir,
            'results': results
        })
        
        print(f"Analysis complete: {video_name}")
        
    except Exception as e:
        print(f"Analysis error: {e}")
        current_analysis['running'] = False
        socketio.emit('analysis_error', {
            'video_name': video_name,
            'error': str(e)
        })


def load_analysis_results(video_name):
    """Load analysis results from files"""
    results_path = os.path.join(RESULTS_DIR, f'{video_name}_analysis')
    
    results = {
        'video_name': video_name,
        'summary': None,
        'alerts': [],
        'total_frames': 0,
        'total_alerts': 0
    }
    
    # Load summary
    summary_file = os.path.join(results_path, 'summary.txt')
    if os.path.exists(summary_file):
        with open(summary_file, 'r') as f:
            results['summary'] = f.read()
    
    # Load alerts
    alerts_file = os.path.join(results_path, 'alerts.json')
    if os.path.exists(alerts_file):
        with open(alerts_file, 'r') as f:
            alerts_data = json.load(f)
            results['alerts'] = alerts_data.get('alerts', [])
            results['total_alerts'] = alerts_data.get('total_alerts', 0)
    
    # Count frames
    csv_file = os.path.join(results_path, 'queue_statistics.csv')
    if os.path.exists(csv_file):
        with open(csv_file, 'r') as f:
            results['total_frames'] = sum(1 for _ in f) - 1  # Exclude header
    
    return results


def get_current_stats(video_name):
    """Get current statistics for a video"""
    csv_file = os.path.join(RESULTS_DIR, f'{video_name}_analysis', 'queue_statistics.csv')
    
    if not os.path.exists(csv_file):
        return None
    
    # Read last row
    with open(csv_file, 'r') as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        if rows:
            last_row = rows[-1]
            return {
                'in_queue': int(last_row['in_queue']),
                'at_cashdesk': int(last_row['at_cashdesk']),
                'avg_wait_time': float(last_row['avg_wait_time']),
                'total_frames': len(rows)
            }
    
    return None


# ============================================================================
# Main
# ============================================================================

if __name__ == '__main__':
    print("=" * 70)
    print("🚀 Queue Monitoring API Server")
    print("=" * 70)
    print(f"📁 Base directory: {BASE_DIR}")
    print(f"🎥 Videos directory: {TEST_DIR}")
    print(f"📊 Results directory: {RESULTS_DIR}")
    print("=" * 70)
    print("🌐 API Endpoints:")
    print("   GET  /api/videos          - List available videos")
    print("   POST /api/analyze         - Start analysis")
    print("   GET  /api/status          - Get analysis status")
    print("   POST /api/stop            - Stop analysis")
    print("   GET  /api/results/<name>  - Get results")
    print("   GET  /api/stats/<name>    - Get statistics")
    print("   GET  /api/alerts/<name>   - Get alerts")
    print("   GET  /api/stream/<name>   - Stream real-time data")
    print("=" * 70)
    print("🔌 WebSocket Events:")
    print("   connect       - Client connects")
    print("   disconnect    - Client disconnects")
    print("   request_update - Request data update")
    print("=" * 70)
    print("✅ Server starting on http://localhost:5000")
    print("📊 Dashboard: http://localhost:5000/dashboard")
    print("=" * 70)
    
    # Run server
    socketio.run(app, host='0.0.0.0', port=5000, debug=True)
