# 🎯 Smart Queue Monitoring System

An advanced AI-powered queue monitoring system that uses computer vision (YOLOv8 + DeepSORT) to track customers in real-time, calculate wait times, and provide actionable insights through an interactive dashboard.


## ✨ Key Features

- **🤖 Real-time Person Detection**: YOLOv8 model for accurate person detection
- **📍 Multi-Zone Tracking**: Define custom zones (Queue, Cashdesk, Completed) via interactive tool
- **⏱️ Wait Time Analysis**: Precise calculation of customer wait times with decimal precision
- **📊 Interactive Dashboard**: Real-time visualization with synchronized video playback
- **📈 Live Charts**: Dynamic charts showing wait time trends and customer distribution
- **📋 Customer Status Table**: Real-time tracking of individual customers
- **💾 CSV Export**: Detailed statistics exported for further analysis

## 🎬 Demo

The system tracks customers through three main zones:
1. **Queue Zone** (Yellow): Customers waiting for service
2. **Cashdesk Zone** (Red): Customers being served
3. **Completed Zone** (Green): Customers who have finished

## 🚀 Main Features

### Video Analysis
- Frame-by-frame person detection and tracking
- Zone-based customer journey tracking
- Automatic wait time calculation
- Real-time statistics generation

### Dashboard
- Synchronized video playback with live statistics
- Three main metrics cards:
  - **En Queue**: Number of waiting customers
  - **À la Caisse**: Customers being served
  - **Temps d'Attente Moyen**: Average wait time
- **Real-time Charts**:
  - Wait time trend (30-second sliding window)
  - Customer distribution pie chart
- **Customer Status Table**: Live tracking of each customer
 
## 📋 Requirements

### Software Dependencies
```bash
# Core dependencies
- Python >= 3.10
- OpenCV (cv2)
- Ultralytics YOLOv8
- NumPy
- Supervision (for tracking)
```

### Hardware Requirements
- CPU: Any modern processor (Intel/AMD)
- RAM: 8GB minimum, 16GB recommended
- GPU: Optional (NVIDIA GPU with CUDA support for faster inference)
- Storage: 2GB free space for models and outputs

## 🛠️ Installation

### 1. Clone the Repository
```bash
git clone https://github.com/AbdelmalekAbed/SmartQueue.git
cd SmartQueue
```

### 2. Install Dependencies
```bash
pip install ultralytics opencv-python numpy supervision
```

### 3. Download YOLOv8 Model
The YOLOv8n model will be automatically downloaded on first run, or you can manually download:
```bash
# The system uses yolov8n.pt by default
```

## 🎮 Usage

### Step 1: Define Zones (Interactive)
```bash
python queue_analyzer.py test/queue_2.mp4 --output-dir results/queue_2_analysis
```
This opens an interactive window where you can:
1. Click to define zone boundaries (Queue, Cashdesk, Completed)
2. Right-click to complete a zone
3. Press 's' to save and start analysis

## 📸 How It Works

### Detection Pipeline
1. **Video Input**: Load video file (MP4, AVI, etc.)
2. **YOLOv8 Detection**: Detect persons in each frame with bounding boxes
3. **DeepSORT Tracking**: Assign unique IDs and track customers across frames
4. **Zone Classification**: Determine which zone each customer is in
5. **Statistics Calculation**: Compute wait times, queue lengths, and metrics
6. **Visualization**: Draw zones, bounding boxes, IDs, and wait times on video
7. **CSV Export**: Save frame-by-frame statistics for dashboard consumption

### Tracking Logic
- **New Customer**: Enters queue zone → timer starts
- **At Cashdesk**: Moves to cashdesk zone → wait time calculated
- **Completed**: Moves to completed zone → removed from active tracking
- **Worker Detection**: People not following customer flow are classified as workers

### Step 3: View Dashboard
```bash
# Start a simple HTTP server
python -m http.server 8000

# Open in browser
firefox http://localhost:8000/dashboard_clean.html
```

## 📊 Output Files

After analysis, the system generates:

```
results/queue_2_analysis/
├── output_video_web.mp4      # Annotated video with tracking
├── queue_statistics.csv       # Frame-by-frame statistics
└── summary.txt                # Overall analysis summary
```

### CSV Format (11 columns)
```csv
frame, time_sec, total_people, customers, workers,
in_queue, at_cashdesk, completed_customers,
avg_wait_time, max_wait_time, min_wait_time
```

## 🎯 Dashboard Features

### Real-Time Metrics
- **En Queue**: Live count of customers waiting in queue (yellow zone)
- **À la Caisse**: Live count of customers being served (red zone)  
- **Temps d'Attente Moyen**: Average wait time across all customers

### Interactive Charts
- **Wait Time Chart**: Line graph showing 30-second sliding window of average wait times
- **Distribution Chart**: Pie chart showing customer distribution across zones

### Customer Table
Real-time table showing individual customer tracking:
- Customer ID
- Current zone (Queue/Cashdesk/Completed)
- Wait time (in seconds)
- Color-coded status

## 🔧 Configuration

### Zone Definitions
Zones are stored in `zones.json` (auto-generated or manually created):
```json
{
  "queue": [[x1,y1], [x2,y2], [x3,y3], [x4,y4]],
  "cashdesk": [[x1,y1], [x2,y2], [x3,y3], [x4,y4]],
  "completed": [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]
}
```

### Customization Options
Edit `queue_analyzer.py` for:
- Detection confidence threshold (default: 0.3)
- IOU threshold for NMS (default: 0.5)
- Tracking parameters (age, n_init)
- Zone colors and labels

## 🧪 Testing with Sample Data

Generate test CSV data for dashboard testing:
```bash
python generate_clean_data.py
```
This creates realistic queue statistics without running video analysis.

## 🐛 Troubleshooting

### Video Not Playing
- Check video codec: Use MP4 with H.264 encoding
- Verify video path in dashboard HTML
- Ensure HTTP server is running

### No Detection Results
- Verify YOLOv8 model is downloaded
- Check video format is supported by OpenCV
- Ensure zones are properly defined

### Dashboard Not Updating
- Confirm CSV file exists in correct path
- Check browser console for JavaScript errors
- Verify video and CSV are synchronized (matching frame counts)

## 📈 Performance Tips

### Improve Detection Accuracy
- Adjust confidence threshold in `queue_analyzer.py`
- Use higher YOLOv8 model (yolov8s, yolov8m) for better accuracy
- Ensure good lighting in video footage

### Optimize Processing Speed
- Use GPU acceleration if available
- Lower video resolution for faster processing
- Use YOLOv8n (nano) model for speed
- Process fewer frames (skip frames)

## 🤝 Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

## 📝 Project Structure

```
Smart-Queue-Monitoring-System/
├── queue_analyzer.py          # Main analysis engine
├── dashboard_clean.html       # Real-time dashboard
├── generate_clean_data.py     # Test data generator
├── zones.json                 # Zone definitions (auto-generated)
├── test/                      # Test videos
│   └── queue_2.mp4
├── results/                   # Output directory
│   └── queue_2_analysis/
│       ├── output_video_web.mp4
│       ├── queue_statistics.csv
│       └── summary.txt
└── README.md
```

## License
The contents of this repository are covered under the [MIT License](https://github.com/ObinnaIheanachor/Smart-Queue-Monitoring-System/blob/master/LICENSE)
