#!/usr/bin/env python3
"""
ALL-IN-ONE QUEUE ANALYZER
Draw zones → Process video → Calculate wait times

Workflow:
1. Draw zones interactively on video frame
2. Automatically process video with YOLOv8 + tracking
3. Calculate customer wait times
4. Generate output video and statistics
5. Display results

No crashes, no complex commands - just run and draw!
"""

import os
os.environ.setdefault("PALIGEMMA_ENABLED", "False")
os.environ.setdefault("FLORENCE2_ENABLED", "False")
os.environ.setdefault("QWEN_2_5_ENABLED", "False")
os.environ.setdefault("CORE_MODEL_SAM_ENABLED", "False")
os.environ.setdefault("CORE_MODEL_SAM2_ENABLED", "False")
os.environ.setdefault("CORE_MODEL_CLIP_ENABLED", "False")
os.environ.setdefault("CORE_MODEL_GAZE_ENABLED", "False")
os.environ.setdefault("SMOLVLM2_ENABLED", "False")
os.environ.setdefault("DEPTH_ESTIMATION_ENABLED", "False")
os.environ.setdefault("MOONDREAM2_ENABLED", "False")
os.environ.setdefault("CORE_MODEL_TROCR_ENABLED", "False")
os.environ.setdefault("CORE_MODEL_GROUNDINGDINO_ENABLED", "False")
os.environ.setdefault("CORE_MODEL_YOLO_WORLD_ENABLED", "False")
os.environ.setdefault("CORE_MODEL_PE_ENABLED", "False")

import json
import time
import csv
import argparse
import sys
from typing import List, Dict, Optional
from dataclasses import dataclass, field
import cv2
import numpy as np
import supervision as sv
from inference import get_model


# ============================================================================
# PART 1: INTERACTIVE ZONE DRAWING
# ============================================================================

class ZoneDrawer:
    """Interactive zone drawing on video frame"""
    
    def __init__(self, video_path: str):
        self.video_path = video_path
        
        # Open video and get first frame
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            raise ValueError(f"Cannot open video: {video_path}")
        
        ret, frame = cap.read()
        cap.release()
        
        if not ret:
            raise ValueError("Cannot read first frame from video")
        
        self.original_frame = frame.copy()
        self.frame = frame.copy()
        self.height, self.width = frame.shape[:2]
        
        # State
        self.polygons = []
        self.polygon_names = []
        self.current_polygon = []
        self.drawing_complete = False
        
        # Colors
        self.colors = [
            (0, 255, 0),      # Green - Queue Line
            (0, 0, 255),      # Red - Cash Desk
            (128, 128, 128),  # Gray - Worker Zone
            (255, 255, 0),    # Cyan
            (255, 0, 255),    # Magenta
        ]
        
        print("\n" + "="*70)
        print("ZONE DRAWING - Interactive Mode")
        print("="*70)
        print(f"\nVideo: {video_path}")
        print(f"Resolution: {self.width}x{self.height}")
        print("\n📝 DRAW YOUR ZONES:")
        print("  Zone 1: QUEUE LINE - Where customers wait")
        print("  Zone 2: CASH DESK - Where customers are served")
        print("  Zone 3: WORKER ZONE (optional) - Behind counter")
        print("\n⌨️  CONTROLS:")
        print("  LEFT CLICK  : Add point")
        print("  RIGHT CLICK : Complete zone")
        print("  'r' : Reset current polygon")
        print("  'u' : Undo last zone")
        print("  'SPACE' or 's' : Finish and start processing")
        print("  'q' : Cancel")
        print("="*70 + "\n")
    
    def mouse_callback(self, event, x, y, flags, param):
        """Handle mouse events"""
        if event == cv2.EVENT_LBUTTONDOWN:
            self.current_polygon.append([x, y])
            print(f"  ✓ Point {len(self.current_polygon)}: ({x}, {y})")
            self.redraw()
            
        elif event == cv2.EVENT_RBUTTONDOWN:
            if len(self.current_polygon) >= 3:
                zone_name = self.get_zone_name()
                self.polygons.append(self.current_polygon.copy())
                self.polygon_names.append(zone_name)
                print(f"  ✓ {zone_name} completed! ({len(self.current_polygon)} points)\n")
                self.current_polygon = []
                self.redraw()
            else:
                print("  ⚠️  Need at least 3 points!")
    
    def get_zone_name(self) -> str:
        """Auto-generate zone name"""
        zone_num = len(self.polygons) + 1
        names = {
            1: "Queue Line",
            2: "Cash Desk",
            3: "Worker Zone",
            4: "Zone 4",
            5: "Zone 5"
        }
        return names.get(zone_num, f"Zone {zone_num}")
    
    def redraw(self):
        """Redraw frame with polygons"""
        self.frame = self.original_frame.copy()
        
        # Draw completed polygons
        for idx, (polygon, name) in enumerate(zip(self.polygons, self.polygon_names)):
            color = self.colors[idx % len(self.colors)]
            pts = np.array(polygon, dtype=np.int32)
            
            # Semi-transparent fill
            overlay = self.frame.copy()
            cv2.fillPoly(overlay, [pts], color)
            self.frame = cv2.addWeighted(self.frame, 0.7, overlay, 0.3, 0)
            
            # Outline and points
            cv2.polylines(self.frame, [pts], True, color, 3)
            for point in polygon:
                cv2.circle(self.frame, tuple(point), 5, color, -1)
            
            # Label
            centroid = pts.mean(axis=0).astype(int)
            label = f"Zone {idx+1}: {name}"
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.7, 2)
            cv2.rectangle(self.frame, (centroid[0]-10, centroid[1]-th-10),
                         (centroid[0]+tw+10, centroid[1]+5), (0, 0, 0), -1)
            cv2.putText(self.frame, label, (centroid[0], centroid[1]),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        
        # Draw current polygon
        if self.current_polygon:
            for point in self.current_polygon:
                cv2.circle(self.frame, tuple(point), 7, (255, 255, 255), -1)
            
            if len(self.current_polygon) > 1:
                for i in range(len(self.current_polygon) - 1):
                    cv2.line(self.frame, tuple(self.current_polygon[i]),
                            tuple(self.current_polygon[i+1]), (255, 255, 255), 2)
                
                if len(self.current_polygon) >= 3:
                    cv2.line(self.frame, tuple(self.current_polygon[-1]),
                            tuple(self.current_polygon[0]), (255, 255, 0), 2)
        
        # Status bar
        status = f"Zones: {len(self.polygons)} | Current: {len(self.current_polygon)} points"
        if len(self.polygons) >= 2:
            status += " | Press SPACE to finish!"
        
        cv2.rectangle(self.frame, (0, 0), (self.width, 40), (0, 0, 0), -1)
        cv2.putText(self.frame, status, (10, 25),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        
        # Instructions
        inst = "LEFT: Add point | RIGHT: Complete | SPACE: Start processing | Q: Quit"
        cv2.rectangle(self.frame, (0, self.height-35), (self.width, self.height), (0, 0, 0), -1)
        cv2.putText(self.frame, inst, (10, self.height-10),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
        
        cv2.imshow("Draw Zones", self.frame)
    
    def run(self) -> Optional[dict]:
        """Run drawing interface, return zones config"""
        window_name = "Draw Zones"
        cv2.namedWindow(window_name)
        cv2.setMouseCallback(window_name, self.mouse_callback)
        
        self.redraw()
        
        while True:
            key = cv2.waitKey(1) & 0xFF
            
            if key == ord('q'):
                print("\n❌ Cancelled by user")
                cv2.destroyAllWindows()
                return None
            
            elif key == ord(' ') or key == ord('s'):
                if len(self.polygons) >= 2:
                    self.drawing_complete = True
                    break
                else:
                    print("\n⚠️  Need at least 2 zones (Queue Line + Cash Desk)")
            
            elif key == ord('r'):
                if self.current_polygon:
                    print(f"  🔄 Reset current polygon")
                    self.current_polygon = []
                    self.redraw()
            
            elif key == ord('u'):
                if self.polygons:
                    removed = self.polygon_names.pop()
                    self.polygons.pop()
                    print(f"  ⏪ Removed: {removed}")
                    self.redraw()
        
        # Show "Processing..." message on the same window
        processing_frame = self.frame.copy()
        overlay = processing_frame.copy()
        cv2.rectangle(overlay, (0, 0), (self.width, self.height), (0, 0, 0), -1)
        processing_frame = cv2.addWeighted(processing_frame, 0.3, overlay, 0.7, 0)
        
        cv2.putText(processing_frame, "ZONES SAVED!", 
                   (self.width//2 - 150, self.height//2 - 50),
                   cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 255, 0), 3)
        cv2.putText(processing_frame, "Starting analysis...", 
                   (self.width//2 - 180, self.height//2 + 20),
                   cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)
        cv2.imshow(window_name, processing_frame)
        cv2.waitKey(1000)  # Show message for 1 second
        
        cv2.destroyAllWindows()
        
        # Create zones config
        config = {"zones": []}
        for polygon, name in zip(self.polygons, self.polygon_names):
            config["zones"].append({
                "name": name,
                "polygon": polygon
            })
        
        print("\n✓ Zone drawing complete!")
        print(f"  Total zones: {len(self.polygons)}")
        for idx, name in enumerate(self.polygon_names):
            print(f"    Zone {idx+1}: {name}")
        print()
        
        return config


# ============================================================================
# PART 2: QUEUE MONITORING & WAIT TIME CALCULATION
# ============================================================================

@dataclass
class CustomerJourney:
    """Track individual customer journey"""
    tracker_id: int
    first_seen_frame: int
    first_seen_time: float
    
    queue_entry_time: Optional[float] = None
    queue_entry_frame: Optional[int] = None
    service_entry_time: Optional[float] = None
    service_entry_frame: Optional[int] = None
    last_seen_frame: Optional[int] = None
    last_seen_time: Optional[float] = None
    
    current_zone: Optional[int] = None
    zone_history: list = field(default_factory=list)
    reached_cashdesk: bool = False  # Did they reach cash desk?
    
    wait_time: Optional[float] = None
    is_worker: bool = False
    is_completed: bool = False  # Only True if they left and never came back
    frames_since_last_seen: int = 0  # Track absence


class QueueMonitor:
    """Monitor queue and calculate wait times"""
    
    QUEUE_ZONE_IDX = 0
    CASHDESK_ZONE_IDX = 1
    ABSENCE_THRESHOLD = 30  # Frames without seeing person = they left (30 frames = 1-2 seconds)
    
    def __init__(self, zones_config: dict, worker_zone_indices: List[int], fps: float):
        self.fps = fps
        self.worker_zone_indices = worker_zone_indices
        
        self.zones = []
        self.zone_names = []
        self.zone_polygons = []
        
        for zone_data in zones_config['zones']:
            polygon = np.array(zone_data['polygon'], dtype=np.int32)
            self.zone_polygons.append(polygon)
            self.zone_names.append(zone_data['name'])
            self.zones.append(sv.PolygonZone(polygon=polygon))
        
        self.customers: Dict[int, CustomerJourney] = {}
        self.completed_customers: List[CustomerJourney] = []  # Confirmed completed
        self.frame_count = 0
        self.queue_started = False  # Flag to indicate if queue system is active
        self.queue_start_time = None  # When the queue system was activated
        
        # SYSTÈME D'ALERTES
        self.ALERT_THRESHOLD = 120.0  # 2 minutes = 120 secondes
        self.alerts = []  # Liste des alertes déclenchées
        self.alerted_customers = set()  # IDs des clients déjà alertés (pour éviter les doublons)
    
    def _get_zone_for_bbox(self, bbox: np.ndarray) -> Optional[int]:
        """Get zone index for bbox center"""
        center_x = (bbox[0] + bbox[2]) / 2
        center_y = (bbox[1] + bbox[3]) / 2
        
        for idx, polygon in enumerate(self.zone_polygons):
            result = cv2.pointPolygonTest(polygon, (center_x, center_y), False)
            if result >= 0:
                return idx
        return None
    
    def _is_in_worker_zone(self, zone_idx: Optional[int]) -> bool:
        """Check if in worker zone"""
        return zone_idx is not None and zone_idx in self.worker_zone_indices
    
    def update(self, detections: sv.Detections, frame_id: int) -> Dict:
        """Update tracking with complete journey validation"""
        self.frame_count = frame_id
        current_time = frame_id / self.fps
        
        active_customers = []
        active_workers = []
        in_queue = 0
        at_cashdesk = 0
        currently_seen_ids = set()
        
        # Process current detections
        for i, tracker_id in enumerate(detections.tracker_id):
            currently_seen_ids.add(tracker_id)
            bbox = detections.xyxy[i]
            zone_idx = self._get_zone_for_bbox(bbox)
            
            # Initialize new person
            if tracker_id not in self.customers:
                is_worker = self._is_in_worker_zone(zone_idx)
                self.customers[tracker_id] = CustomerJourney(
                    tracker_id=tracker_id,
                    first_seen_frame=frame_id,
                    first_seen_time=current_time,
                    current_zone=zone_idx,
                    is_worker=is_worker,
                    last_seen_frame=frame_id,
                    last_seen_time=current_time
                )
                
                # If first seen in queue, start timer
                if zone_idx == self.QUEUE_ZONE_IDX and not is_worker:
                    self.customers[tracker_id].queue_entry_time = current_time
                    self.customers[tracker_id].queue_entry_frame = frame_id
            
            # Update existing person
            customer = self.customers[tracker_id]
            customer.last_seen_frame = frame_id
            customer.last_seen_time = current_time
            customer.frames_since_last_seen = 0  # Reset absence counter
            
            old_zone = customer.current_zone
            customer.current_zone = zone_idx
            
            # Track zone changes
            if zone_idx is not None and zone_idx != old_zone:
                if zone_idx not in customer.zone_history:
                    customer.zone_history.append(zone_idx)
                
                # Reaching cash desk - ACTIVATES THE QUEUE SYSTEM
                if zone_idx == self.CASHDESK_ZONE_IDX and not customer.reached_cashdesk:
                    customer.reached_cashdesk = True
                    customer.service_entry_time = current_time
                    customer.service_entry_frame = frame_id
                    
                    # First person to reach cashdesk activates the queue
                    if not self.queue_started:
                        self.queue_started = True
                        self.queue_start_time = current_time
                        print(f"\n  🎬 QUEUE ACTIVATED: First person reached cashdesk at {current_time:.1f}s")
                        print(f"  ⏱️  Timer now starts for people in queue...")
                        
                        # Start timers for people ALREADY in queue
                        for cid, c in self.customers.items():
                            if (c.current_zone == self.QUEUE_ZONE_IDX and 
                                c.queue_entry_time is None and 
                                not c.is_worker):
                                c.queue_entry_time = current_time
                                c.queue_entry_frame = frame_id
                                print(f"  ⏱️  C{cid}: Already in queue, timer started at {current_time:.1f}s")
                    
                    # Calculate wait time if they were in queue AFTER queue started
                    if customer.queue_entry_time is not None and customer.queue_entry_time >= self.queue_start_time:
                        customer.wait_time = current_time - customer.queue_entry_time
                        print(f"  ✓ C{tracker_id}: Waited {customer.wait_time:.1f}s")
                
                # Entering queue - start timer ONLY if queue is already active
                if zone_idx == self.QUEUE_ZONE_IDX and customer.queue_entry_time is None:
                    if self.queue_started:
                        # Queue is active, start timer
                        customer.queue_entry_time = current_time
                        customer.queue_entry_frame = frame_id
                        print(f"  ⏱️  C{tracker_id}: Entered queue at {current_time:.1f}s (timer started)")
                    else:
                        # Queue not yet active, mark as waiting but don't start timer
                        customer.queue_entry_time = None
            
            # Categorize active people
            if customer.is_worker:
                active_workers.append(tracker_id)
            else:
                active_customers.append(tracker_id)
                
                if zone_idx == self.QUEUE_ZONE_IDX:
                    in_queue += 1
                elif zone_idx == self.CASHDESK_ZONE_IDX:
                    at_cashdesk += 1
        
        # Check for people who left (not seen in current frame)
        for tracker_id, customer in self.customers.items():
            if tracker_id not in currently_seen_ids and not customer.is_completed:
                customer.frames_since_last_seen += 1
                
                # If absent for threshold frames AND reached cash desk = completed journey
                if (customer.frames_since_last_seen >= self.ABSENCE_THRESHOLD and 
                    customer.reached_cashdesk and 
                    customer.wait_time is not None):
                    
                    customer.is_completed = True
                    self.completed_customers.append(customer)
                    print(f"  ✓ Customer {tracker_id} completed journey: {customer.wait_time:.2f}s wait time")
        
        # Calculate real-time statistics from COMPLETED customers only
        completed_wait_times = [c.wait_time for c in self.completed_customers if c.wait_time is not None]
        avg_wait_time = np.mean(completed_wait_times) if completed_wait_times else 0.0
        max_wait_time = np.max(completed_wait_times) if completed_wait_times else 0.0
        min_wait_time = np.min(completed_wait_times) if completed_wait_times else 0.0
        
        # ====================================================================
        # VÉRIFICATION DES ALERTES (Temps d'attente > 2 minutes)
        # ====================================================================
        current_alerts = []
        # Check ALL customers, not just currently seen (they might not be detected every frame)
        for tid, customer in self.customers.items():
            # Only check customers who:
            # 1. Are not workers
            # 2. Have entered the queue (queue_entry_time is set)
            # 3. Haven't reached cashdesk yet (still waiting)
            # 4. Haven't been marked as completed
            if (customer and 
                not customer.is_worker and 
                customer.queue_entry_time is not None and
                not customer.reached_cashdesk and
                not customer.is_completed):
                
                # Calculer le temps d'attente actuel
                current_wait = current_time - customer.queue_entry_time
                
                # Alerte si > 2 minutes (120 secondes)
                if current_wait > self.ALERT_THRESHOLD and tid not in self.alerted_customers:
                    alert = {
                        'customer_id': tid,
                        'wait_time': current_wait,
                        'frame': frame_id,
                        'time': current_time
                    }
                    self.alerts.append(alert)
                    self.alerted_customers.add(tid)
                    current_alerts.append(tid)
                    
                    print(f"\n  {'='*60}")
                    print(f"  🚨 ALERTE : TEMPS D'ATTENTE EXCESSIF !")
                    print(f"  {'='*60}")
                    print(f"  Client C{tid} attend depuis {current_wait:.1f}s ({current_wait/60:.1f} min)")
                    print(f"  Seuil : {self.ALERT_THRESHOLD}s (2 minutes)")
                    print(f"  Temps : {current_time:.1f}s dans la vidéo")
                    print(f"  {'='*60}\n")
        
        return {
            'frame': frame_id,
            'time': current_time,
            'total_people': len(detections),
            'customers': len(active_customers),
            'workers': len(active_workers),
            'in_queue': in_queue,
            'at_cashdesk': at_cashdesk,
            'completed_customers': len(self.completed_customers),
            'avg_wait_time': avg_wait_time,
            'max_wait_time': max_wait_time,
            'min_wait_time': min_wait_time,
            'customer_ids': active_customers,
            'worker_ids': active_workers,
            'alerts': current_alerts,  # Alertes déclenchées dans cette frame
            'total_alerts': len(self.alerts)  # Total des alertes depuis le début
        }
    
    def get_customer_label(self, tracker_id: int) -> str:
        """Get label for customer"""
        if tracker_id not in self.customers:
            return f"ID {tracker_id}"
        
        customer = self.customers[tracker_id]
        
        if customer.is_worker:
            return f"Worker #{tracker_id}"
        
        if customer.wait_time is not None:
            return f"C{tracker_id} | Wait: {customer.wait_time:.1f}s"
        elif customer.queue_entry_time is not None:
            waiting_time = self.frame_count / self.fps - customer.queue_entry_time
            return f"C{tracker_id} | Waiting: {waiting_time:.1f}s"
        else:
            zone_name = self.zone_names[customer.current_zone] if customer.current_zone is not None else "Unknown"
            return f"C{tracker_id} | {zone_name}"
    
    def get_summary(self) -> Dict:
        """Get final statistics - only completed journeys"""
        # Only count customers who: entered queue → reached cash desk → left and never returned
        wait_times = [c.wait_time for c in self.completed_customers if c.wait_time is not None]
        
        all_customers = [c for c in self.customers.values() if not c.is_worker]
        reached_cashdesk = [c for c in all_customers if c.reached_cashdesk]
        
        return {
            'total_tracked': len(self.customers),
            'total_customers': len(all_customers),
            'total_workers': len([c for c in self.customers.values() if c.is_worker]),
            'reached_cashdesk': len(reached_cashdesk),
            'completed_journeys': len(self.completed_customers),
            'incomplete_journeys': len(reached_cashdesk) - len(self.completed_customers),
            'avg_wait_time': np.mean(wait_times) if wait_times else 0.0,
            'min_wait_time': np.min(wait_times) if wait_times else 0.0,
            'max_wait_time': np.max(wait_times) if wait_times else 0.0,
            'std_wait_time': np.std(wait_times) if wait_times else 0.0,
            'total_wait_time': sum(wait_times) if wait_times else 0.0,
            'wait_times': wait_times
        }


# ============================================================================
# PART 3: VIDEO PROCESSING
# ============================================================================

def process_video(video_path: str, zones_config: dict, worker_zone_indices: List[int],
                 output_dir: str, confidence: float = 0.45):
    """Process video with monitoring"""
    
    os.makedirs(output_dir, exist_ok=True)
    output_video = os.path.join(output_dir, 'output_video.mp4')
    output_csv = os.path.join(output_dir, 'queue_statistics.csv')
    output_summary = os.path.join(output_dir, 'summary.txt')
    
    print("\n" + "="*70)
    print("VIDEO PROCESSING - Starting Analysis")
    print("="*70)
    
    # Load model
    print("\n[1/5] Loading YOLOv8 model...")
    try:
        model = get_model(model_id="yolov8s-640")
        print("✓ Model loaded")
    except Exception as e:
        print(f"❌ Error loading model: {e}")
        raise
    
    # Open video
    print("\n[2/5] Opening video...")
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise ValueError(f"Cannot open video: {video_path}")
    
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    
    print(f"✓ Video: {width}x{height} @ {fps:.2f} FPS")
    print(f"  Duration: {total_frames/fps:.1f}s ({total_frames} frames)")
    
    # Initialize monitor
    print("\n[3/5] Initializing queue monitor...")
    monitor = QueueMonitor(zones_config, worker_zone_indices, fps)
    
    byte_tracker = sv.ByteTrack(
        track_activation_threshold=confidence,
        lost_track_buffer=60,
        minimum_matching_threshold=0.85,
        frame_rate=fps
    )
    print("✓ Tracker initialized")
    
    # Video writer - Adjusted for header
    print("\n[4/5] Setting up video writer...")
    header_height = 90
    output_height = height + header_height
    writer = None
    for fourcc_code in ['mp4v', 'XVID', 'avc1', 'MJPG']:
        fourcc = cv2.VideoWriter_fourcc(*fourcc_code)
        temp_writer = cv2.VideoWriter(output_video, fourcc, fps, (width, output_height))
        if temp_writer.isOpened():
            writer = temp_writer
            print(f"✓ VideoWriter: {fourcc_code} (Resolution: {width}x{output_height})")
            break
        temp_writer.release()
    
    if writer is None:
        raise RuntimeError("Failed to initialize VideoWriter")
    
    # Annotators
    box_annotator = sv.BoxAnnotator(thickness=2)
    label_annotator = sv.LabelAnnotator(text_thickness=2, text_scale=0.6)
    trace_annotator = sv.TraceAnnotator(thickness=2, trace_length=60)
    
    # CSV
    csv_file = open(output_csv, 'w', newline='')
    csv_writer = csv.writer(csv_file)
    csv_writer.writerow([
        'frame', 'time_sec', 'total_people', 'customers', 'workers',
        'in_queue', 'at_cashdesk', 'completed_customers', 'avg_wait_time', 'max_wait_time', 'min_wait_time'
    ])
    
    # Process
    print("\n[5/5] Processing video...")
    print("📺 Opening live analysis window NOW...\n")
    frame_id = 0
    start_time = time.time()
    
    # Create and show window immediately for real-time display
    window_name = "🎯 Analyse de Queue - TEMPS D'ATTENTE (Appuyez 'q' pour arreter)"
    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(window_name, 1280, 720)  # Larger display window
    
    # Show a "Starting..." frame immediately
    first_ret, first_frame = cap.read()
    if first_ret:
        # Create starting frame with header
        starting_frame_full = np.zeros((output_height, width, 3), dtype=np.uint8)
        starting_header = np.zeros((header_height, width, 3), dtype=np.uint8)
        starting_header[:] = (40, 40, 40)
        
        cv2.putText(starting_header, "DEMARRAGE DE L'ANALYSE...", 
                   (width//2 - 250, 50),
                   cv2.FONT_HERSHEY_DUPLEX, 1.2, (0, 255, 0), 2)
        
        starting_frame_full[:header_height] = starting_header
        starting_frame_full[header_height:] = first_frame
        
        cv2.imshow(window_name, starting_frame_full)
        cv2.waitKey(500)  # Show for 0.5 seconds
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)  # Reset to beginning
    
    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            
            # Detect
            results = model.infer(frame, confidence=confidence)[0]
            detections = sv.Detections.from_inference(results)
            detections = detections[detections.class_id == 0]  # Person class
            
            # Track
            detections = byte_tracker.update_with_detections(detections)
            
            # Update monitor
            stats = monitor.update(detections, frame_id)
            
            # CSV
            csv_writer.writerow([
                stats['frame'], stats['time'], stats['total_people'],
                stats['customers'], stats['workers'], stats['in_queue'],
                stats['at_cashdesk'], stats['completed_customers'], stats['avg_wait_time'],
                stats['max_wait_time'], stats['min_wait_time']
            ])
            
            # Annotate
            annotated_frame = frame.copy()
            
            # Zones - Draw with semi-transparent fill
            for idx, polygon in enumerate(monitor.zone_polygons):
                color = (0, 255, 0) if idx == 0 else (0, 0, 255) if idx == 1 else (128, 128, 128)
                
                # Semi-transparent zone fill
                overlay = annotated_frame.copy()
                cv2.fillPoly(overlay, [polygon], color)
                cv2.addWeighted(overlay, 0.15, annotated_frame, 0.85, 0, annotated_frame)
                
                # Zone border
                cv2.polylines(annotated_frame, [polygon], True, color, 3)
                
                # Zone label with background
                centroid = polygon.mean(axis=0).astype(int)
                zone_label = monitor.zone_names[idx]
                (tw, th), _ = cv2.getTextSize(zone_label, cv2.FONT_HERSHEY_SIMPLEX, 0.9, 2)
                cv2.rectangle(annotated_frame, 
                             (centroid[0]-5, centroid[1]-th-5),
                             (centroid[0]+tw+5, centroid[1]+5),
                             (0, 0, 0), -1)
                cv2.rectangle(annotated_frame, 
                             (centroid[0]-5, centroid[1]-th-5),
                             (centroid[0]+tw+5, centroid[1]+5),
                             color, 2)
                cv2.putText(annotated_frame, zone_label, 
                           (centroid[0], centroid[1]),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
            
            # Draw tracking traces
            annotated_frame = trace_annotator.annotate(annotated_frame, detections)
            
            # Draw bounding boxes with custom colors
            for i, tracker_id in enumerate(detections.tracker_id):
                bbox = detections.xyxy[i]
                customer = monitor.customers.get(tracker_id)
                
                # Vérifier si ce client a une alerte (temps > 2 min)
                # Check if customer is in the set of alerted customers (ever alerted, not just this frame)
                has_alert = tracker_id in monitor.alerted_customers
                
                # Determine box color based on status
                if customer and customer.is_worker:
                    box_color = (128, 128, 128)  # Gray for workers
                    box_thickness = 3
                elif has_alert:
                    # ALERTE : Rouge vif clignotant
                    box_color = (0, 0, 255) if (frame_id // 10) % 2 == 0 else (0, 0, 200)
                    box_thickness = 5  # Plus épais pour alertes
                elif customer and customer.is_completed:
                    box_color = (0, 255, 0)  # Green for completed
                    box_thickness = 3
                elif customer and customer.service_entry_time is not None:
                    box_color = (0, 165, 255)  # Orange for at cashdesk
                    box_thickness = 3
                else:
                    box_color = (0, 0, 255)  # Red for waiting in queue
                    box_thickness = 3
                
                # Draw box
                cv2.rectangle(annotated_frame, 
                             (int(bbox[0]), int(bbox[1])), 
                             (int(bbox[2]), int(bbox[3])),
                             box_color, box_thickness)
                
                # Prepare label with detailed info
                if customer:
                    if customer.is_worker:
                        label = f"STAFF #{tracker_id}"
                        label_color = (128, 128, 128)
                    elif customer.is_completed:
                        label = f"C{tracker_id} | FINI: {customer.wait_time:.1f}s"
                        label_color = (0, 255, 0)
                    elif customer.service_entry_time is not None:
                        # At cashdesk
                        wait = customer.service_entry_time - customer.queue_entry_time if customer.queue_entry_time else 0
                        label = f"C{tracker_id} | A LA CAISSE: {wait:.1f}s"
                        label_color = (0, 165, 255)
                    elif customer.queue_entry_time is not None:
                        # Waiting in queue with active timer
                        current_wait = (frame_id / fps) - customer.queue_entry_time
                        
                        # ALERTE si temps > 2 minutes
                        if has_alert:
                            minutes = int(current_wait // 60)
                            seconds = int(current_wait % 60)
                            label = f"🚨 C{tracker_id} | ALERTE: {minutes}m{seconds}s 🚨"
                            label_color = (0, 0, 255)  # Rouge vif
                        else:
                            label = f"C{tracker_id} | EN QUEUE: {current_wait:.1f}s"
                            label_color = (0, 0, 255)
                    elif customer.current_zone == monitor.QUEUE_ZONE_IDX:
                        # In queue but timer not started yet (waiting for first person at cashdesk)
                        label = f"C{tracker_id} | ATTENTE..."
                        label_color = (128, 128, 255)
                    else:
                        label = f"C{tracker_id}"
                        label_color = (255, 255, 255)
                else:
                    label = f"ID {tracker_id}"
                    label_color = (255, 255, 255)
                
                # ICÔNE D'ALERTE TRIANGULAIRE si client en alerte
                if has_alert:
                    # Triangle d'alerte au-dessus de la bounding box
                    triangle_size = 30
                    triangle_top_x = int((bbox[0] + bbox[2]) / 2)
                    triangle_top_y = max(int(bbox[1]) - triangle_size - 15, 10)
                    
                    # Points du triangle (pointe vers le bas)
                    pts = np.array([
                        [triangle_top_x, triangle_top_y],  # Pointe du haut
                        [triangle_top_x - triangle_size//2, triangle_top_y + triangle_size],  # Coin bas gauche
                        [triangle_top_x + triangle_size//2, triangle_top_y + triangle_size]   # Coin bas droit
                    ], np.int32)
                    
                    # Couleur clignotante
                    if (frame_id // 5) % 2 == 0:
                        triangle_color = (0, 0, 255)  # Rouge
                    else:
                        triangle_color = (0, 255, 255)  # Jaune
                    
                    cv2.fillPoly(annotated_frame, [pts], triangle_color)
                    cv2.polylines(annotated_frame, [pts], True, (255, 255, 255), 2)
                    
                    # Point d'exclamation au centre du triangle
                    cv2.putText(annotated_frame, "!",
                               (triangle_top_x - 6, triangle_top_y + triangle_size - 5),
                               cv2.FONT_HERSHEY_DUPLEX, 0.8, (255, 255, 255), 2)
                
                # Draw label with background
                label_y = max(int(bbox[1]) - 10, 30)
                (lw, lh), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.7, 2)
                
                # Label background (rouge si alerte, noir sinon)
                bg_color = (0, 0, 139) if has_alert else (0, 0, 0)
                cv2.rectangle(annotated_frame,
                             (int(bbox[0]), label_y - lh - 10),
                             (int(bbox[0]) + lw + 10, label_y),
                             bg_color, -1)
                cv2.rectangle(annotated_frame,
                             (int(bbox[0]), label_y - lh - 10),
                             (int(bbox[0]) + lw + 10, label_y),
                             label_color, 2)
                
                # Label text
                cv2.putText(annotated_frame, label,
                           (int(bbox[0]) + 5, label_y - 5),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
            
            # Professional header panel - Compact but informative
            header_height = 90
            header_panel = np.zeros((header_height, width, 3), dtype=np.uint8)
            header_panel[:] = (40, 40, 40)  # Dark background
            
            # Add gradient effect
            for i in range(header_height):
                alpha = i / header_height
                header_panel[i] = (40 + int(20 * alpha), 40 + int(20 * alpha), 40 + int(20 * alpha))
            
            # Header border
            cv2.line(header_panel, (0, header_height-3), (width, header_height-3), (102, 126, 234), 3)
            
            # Title with queue status indicator
            title_text = "ANALYSE DE QUEUE - TEMPS D'ATTENTE"
            cv2.putText(header_panel, title_text,
                       (20, 30), cv2.FONT_HERSHEY_DUPLEX, 0.8, (255, 255, 255), 2)
            
            # Queue status indicator
            if monitor.queue_started:
                status_text = "ACTIF"
                status_color = (0, 255, 0)
                cv2.circle(header_panel, (width - 100, 25), 8, status_color, -1)
            else:
                status_text = "EN ATTENTE"
                status_color = (128, 128, 128)
                cv2.circle(header_panel, (width - 120, 25), 8, status_color, -1)
            
            cv2.putText(header_panel, status_text,
                       (width - 80, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, status_color, 2)
            
            # Key metrics in compact format - 5 columns
            col_width = width // 5
            
            # Column 1: Queue stats
            col1_x = 20
            cv2.putText(header_panel, f"EN QUEUE:", (col1_x, 55),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.55, (180, 180, 180), 1)
            cv2.putText(header_panel, f"{stats['in_queue']}", (col1_x, 78),
                       cv2.FONT_HERSHEY_DUPLEX, 0.95, (255, 0, 0), 2)
            
            # Column 2: At cashdesk
            col2_x = col_width
            cv2.putText(header_panel, f"A LA CAISSE:", (col2_x, 55),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.55, (180, 180, 180), 1)
            cv2.putText(header_panel, f"{stats['at_cashdesk']}", (col2_x, 78),
                       cv2.FONT_HERSHEY_DUPLEX, 0.95, (0, 165, 255), 2)
            
            # Column 3: Average wait
            col3_x = 2 * col_width
            cv2.putText(header_panel, f"TEMPS MOY:", (col3_x, 55),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.55, (180, 180, 180), 1)
            cv2.putText(header_panel, f"{stats['avg_wait_time']:.1f}s", (col3_x, 78),
                       cv2.FONT_HERSHEY_DUPLEX, 0.95, (0, 255, 0), 2)
            
            # Column 4: Max wait
            col4_x = 3 * col_width
            cv2.putText(header_panel, f"TEMPS MAX:", (col4_x, 55),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.55, (180, 180, 180), 1)
            cv2.putText(header_panel, f"{stats['max_wait_time']:.1f}s", (col4_x, 78),
                       cv2.FONT_HERSHEY_DUPLEX, 0.95, (255, 165, 0), 2)
            
            # Column 5: Completed
            col5_x = 4 * col_width
            cv2.putText(header_panel, f"FINIS:", (col5_x, 55),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.55, (180, 180, 180), 1)
            cv2.putText(header_panel, f"{stats['completed_customers']}", (col5_x, 78),
                       cv2.FONT_HERSHEY_DUPLEX, 0.95, (0, 255, 0), 2)
            
            # PANNEAU D'ALERTE si temps d'attente > 2 minutes
            if stats.get('alerts') and len(stats['alerts']) > 0:
                # Effet clignotant rouge
                if (frame_id // 15) % 2 == 0:
                    alert_color = (0, 0, 255)  # Rouge vif
                else:
                    alert_color = (0, 0, 200)  # Rouge foncé
                
                # Bande d'alerte en bas du header
                alert_y_start = header_height - 25
                cv2.rectangle(header_panel, (0, alert_y_start), (width, header_height-3), alert_color, -1)
                
                alert_text = f"🚨 ALERTE: {len(stats['alerts'])} client(s) attendent > 2 minutes! (Total: {stats['total_alerts']})"
                text_size = cv2.getTextSize(alert_text, cv2.FONT_HERSHEY_DUPLEX, 0.6, 2)[0]
                text_x = (width - text_size[0]) // 2
                cv2.putText(header_panel, alert_text,
                           (text_x, alert_y_start + 17), cv2.FONT_HERSHEY_DUPLEX, 0.6, (255, 255, 255), 2)
            
            # GRAND PANNEAU D'ALERTE VISIBLE SUR LA VIDÉO
            if stats.get('alerts') and len(stats['alerts']) > 0:
                # Position : Coin supérieur droit de la vidéo
                alert_panel_width = 400
                alert_panel_height = 100
                margin = 20
                
                # Position du panneau
                panel_x = width - alert_panel_width - margin
                panel_y = margin
                
                # Effet clignotant pour attirer l'attention
                if (frame_id // 10) % 2 == 0:
                    bg_color = (0, 0, 255)  # Rouge vif
                    border_color = (255, 255, 255)  # Blanc
                else:
                    bg_color = (0, 0, 220)  # Rouge un peu plus foncé
                    border_color = (255, 255, 0)  # Jaune
                
                # Fond semi-transparent
                overlay = annotated_frame.copy()
                cv2.rectangle(overlay, 
                             (panel_x, panel_y), 
                             (panel_x + alert_panel_width, panel_y + alert_panel_height),
                             bg_color, -1)
                cv2.addWeighted(overlay, 0.8, annotated_frame, 0.2, 0, annotated_frame)
                
                # Bordure
                cv2.rectangle(annotated_frame,
                             (panel_x, panel_y),
                             (panel_x + alert_panel_width, panel_y + alert_panel_height),
                             border_color, 4)
                
                # Texte "ALERTE"
                cv2.putText(annotated_frame, "🚨 ALERTE 🚨",
                           (panel_x + 80, panel_y + 35),
                           cv2.FONT_HERSHEY_DUPLEX, 1.0, (255, 255, 255), 3)
                
                # Nombre de clients en alerte
                alert_count_text = f"{len(stats['alerts'])} client(s)"
                cv2.putText(annotated_frame, alert_count_text,
                           (panel_x + 100, panel_y + 65),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
                
                # Texte "attente > 2 min"
                cv2.putText(annotated_frame, "attente > 2 minutes",
                           (panel_x + 80, panel_y + 90),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
            
            # Combine header with frame
            annotated_frame = np.vstack([header_panel, annotated_frame])
            
            writer.write(annotated_frame)
            
            # Display frame in real-time - OPTIMIZED: Show every 3rd frame to speed up
            # This makes processing 3x faster while still showing live progress
            if frame_id % 3 == 0:
                cv2.imshow(window_name, annotated_frame)
                
                # Check for 'q' key to quit early (non-blocking)
                key = cv2.waitKey(1) & 0xFF
                if key == ord('q'):
                    print("\n\n⚠️  Voulez-vous arrêter? Appuyez 'q' encore pour confirmer...")
                    confirm_key = cv2.waitKey(2000) & 0xFF
                    if confirm_key == ord('q'):
                        print("❌ Traitement arrêté par l'utilisateur.")
                        break
                    else:
                        print("✓ Continuation du traitement...")
            
            frame_id += 1
            
            # Progress update every 30 frames
            if frame_id % 30 == 0:
                elapsed = time.time() - start_time
                fps = frame_id / elapsed if elapsed > 0 else 0
                eta = (total_frames - frame_id) / fps if fps > 0 else 0
                print(f"  Progrès: {frame_id}/{total_frames} ({100*frame_id/total_frames:.1f}%) | FPS: {fps:.1f} | ETA: {eta:.0f}s", end='\r')
    
    except Exception as e:
        print(f"\n❌ Error during processing: {e}")
        raise
    finally:
        cap.release()
        writer.release()
        csv_file.close()
        cv2.destroyAllWindows()
    
    elapsed = time.time() - start_time
    print(f"\n✓ Processing complete: {frame_id} frames in {elapsed:.1f}s ({frame_id/elapsed:.1f} FPS)")
    
    # Summary
    print("\n" + "="*70)
    print("RESULTS")
    print("="*70)
    
    summary = monitor.get_summary()
    
    summary_text = f"""QUEUE MONITORING SUMMARY
{"="*70}

Video: {video_path}
Duration: {total_frames/fps:.1f}s ({total_frames} frames)

PEOPLE TRACKED:
  Total: {summary['total_tracked']}
  Customers: {summary['total_customers']}
  Workers: {summary['total_workers']}

CUSTOMER JOURNEY ANALYSIS:
  Reached Cash Desk: {summary['reached_cashdesk']}
  Completed & Left Store: {summary['completed_journeys']} ✓
  Still in Store / Incomplete: {summary['incomplete_journeys']}

JOURNEY DEFINITION:
  A customer is "completed" when they:
  1. Enter queue line (timer starts)
  2. Reach cash desk (timer stops)
  3. Leave store and never return (confirmed complete)
"""
    
    if summary['completed_journeys'] > 0:
        summary_text += f"""
WAIT TIME STATISTICS (Completed Customers Only):
  Total Wait Time: {summary['total_wait_time']:.2f} seconds
  Number of Customers: {summary['completed_journeys']}
  Average Wait Time: {summary['avg_wait_time']:.2f} seconds ⏱️
  Minimum: {summary['min_wait_time']:.2f} seconds
  Maximum: {summary['max_wait_time']:.2f} seconds
  Std Dev: {summary['std_wait_time']:.2f} seconds

Individual Wait Times (Queue → Cash Desk):
"""
        for i, wt in enumerate(summary['wait_times'], 1):
            summary_text += f"  Customer {i}: {wt:.2f}s\n"
    else:
        summary_text += "\n⚠️  No completed journeys found.\n"
        summary_text += "Customers either didn't reach cash desk or are still in the store.\n"
    
    # SECTION ALERTES
    if monitor.alerts:
        summary_text += f"""
╔══════════════════════════════════════════════════════════════╗
║  🚨 ALERTES - TEMPS D'ATTENTE EXCESSIFS (> 2 MINUTES)        ║
╚══════════════════════════════════════════════════════════════╝

Nombre total d'alertes : {len(monitor.alerts)}
Seuil d'alerte : {monitor.ALERT_THRESHOLD}s (2 minutes)

Détails des alertes :
"""
        for i, alert in enumerate(monitor.alerts, 1):
            minutes = int(alert['wait_time'] // 60)
            seconds = int(alert['wait_time'] % 60)
            summary_text += f"  {i}. Client C{alert['customer_id']}\n"
            summary_text += f"     - Temps d'attente : {alert['wait_time']:.1f}s ({minutes}m {seconds}s)\n"
            summary_text += f"     - Moment : {alert['time']:.1f}s dans la vidéo\n"
            summary_text += f"     - Frame : {alert['frame']}\n\n"
    else:
        summary_text += """
✅ Aucune alerte : Tous les clients ont été servis en moins de 2 minutes.
"""
    
    summary_text += f"""
OUTPUT FILES:
  Video: {output_video}
  CSV: {output_csv}
  Summary: {output_summary}
  Alerts: {output_dir}/alerts.json
"""
    
    print(summary_text)
    
    # Save summary
    with open(output_summary, 'w') as f:
        f.write(summary_text)
    
    # Save alerts to JSON
    alerts_file = os.path.join(output_dir, 'alerts.json')
    with open(alerts_file, 'w') as f:
        json.dump({
            'threshold_seconds': monitor.ALERT_THRESHOLD,
            'threshold_minutes': monitor.ALERT_THRESHOLD / 60,
            'total_alerts': len(monitor.alerts),
            'alerts': monitor.alerts
        }, f, indent=2)
    
    if monitor.alerts:
        print(f"\n🚨 {len(monitor.alerts)} alerte(s) enregistrée(s) dans: {alerts_file}")
    
    return summary


# ============================================================================
# PART 4: MAIN WORKFLOW
# ============================================================================

def main():
    parser = argparse.ArgumentParser(
        description='All-in-One Queue Analyzer: Draw zones → Process video → Get wait times'
    )
    parser.add_argument('video', type=str, help='Input video path')
    parser.add_argument('--output-dir', type=str, default=None,
                       help='Output directory (default: auto-generated)')
    parser.add_argument('--worker-zones', type=str, default='',
                       help='Worker zone indices (comma-separated, 0-based). E.g., "2" for Zone 3')
    parser.add_argument('--confidence', type=float, default=0.45,
                       help='Detection confidence threshold')
    parser.add_argument('--skip-drawing', action='store_true',
                       help='Skip drawing, use existing zones.json')
    parser.add_argument('--zones-file', type=str, default='zones_temp.json',
                       help='Zones JSON file (for --skip-drawing)')
    
    args = parser.parse_args()
    
    # Validate video
    if not os.path.exists(args.video):
        print(f"\n❌ Error: Video not found: {args.video}")
        sys.exit(1)
    
    # Auto-generate output directory
    if args.output_dir is None:
        video_basename = os.path.splitext(os.path.basename(args.video))[0]
        args.output_dir = f"results/{video_basename}_analysis"
    
    # Parse worker zones
    worker_zone_indices = []
    if args.worker_zones:
        worker_zone_indices = [int(x.strip()) for x in args.worker_zones.split(',')]
    
    print("\n" + "="*70)
    print("ALL-IN-ONE QUEUE ANALYZER")
    print("="*70)
    print(f"\nInput video: {args.video}")
    print(f"Output directory: {args.output_dir}")
    print(f"Worker zones: {worker_zone_indices if worker_zone_indices else 'None'}")
    print(f"Confidence: {args.confidence}")
    
    # STEP 1: Draw zones (or load existing)
    if args.skip_drawing:
        print(f"\nLoading existing zones from: {args.zones_file}")
        if not os.path.exists(args.zones_file):
            print(f"❌ Error: Zones file not found: {args.zones_file}")
            sys.exit(1)
        with open(args.zones_file, 'r') as f:
            zones_config = json.load(f)
        print(f"✓ Loaded {len(zones_config['zones'])} zones")
    else:
        print("\n" + "="*70)
        print("STEP 1: Draw Your Zones")
        print("="*70)
        print("Opening interactive zone drawing tool...")
        print("Draw at least 2 zones: Queue Line + Cash Desk\n")
        
        try:
            drawer = ZoneDrawer(args.video)
            zones_config = drawer.run()
            
            if zones_config is None:
                print("\n❌ Zone drawing cancelled")
                sys.exit(0)
            
            # Save zones
            with open(args.zones_file, 'w') as f:
                json.dump(zones_config, f, indent=2)
            print(f"✓ Zones saved to: {args.zones_file}")
            
        except Exception as e:
            print(f"\n❌ Error during zone drawing: {e}")
            import traceback
            traceback.print_exc()
            sys.exit(1)
    
    # STEP 2: Process video
    print("\n" + "="*70)
    print("STEP 2: Processing Video")
    print("="*70)
    
    try:
        summary = process_video(
            args.video,
            zones_config,
            worker_zone_indices,
            args.output_dir,
            args.confidence
        )
        
        print("\n" + "="*70)
        print("✅ SUCCESS - Analysis Complete!")
        print("="*70)
        print(f"\n📊 AVERAGE WAIT TIME PER PERSON: {summary['avg_wait_time']:.2f} seconds")
        print(f"📁 Results saved in: {args.output_dir}/")
        print("\n💡 Next steps:")
        print(f"  • Rewatch video: python3 -c \"import cv2; cap=cv2.VideoCapture('{args.output_dir}/output_video.mp4'); [cv2.imshow('Result', f) or cv2.waitKey(30) for ret, f in iter(lambda: cap.read(), (False, None)) if ret]; cap.release(); cv2.destroyAllWindows()\"")
        print(f"  • Read summary: cat {args.output_dir}/summary.txt")
        print(f"  • Analyze CSV: open {args.output_dir}/queue_statistics.csv")
        print(f"  • Watch with VLC: vlc {args.output_dir}/output_video.mp4")
        print("="*70 + "\n")
        
    except Exception as e:
        print(f"\n❌ Error during processing: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


def play_result_video(result_video_path):
    """Play the result video using OpenCV"""
    cap = cv2.VideoCapture(result_video_path)
    if not cap.isOpened():
        print(f"\n❌ Error: Cannot open result video: {result_video_path}")
        return

    print(f"\n🎥 Playing result video: {result_video_path}")
    while True:
        ret, frame = cap.read()
        if not ret:
            break

        cv2.imshow("Result Video", frame)
        if cv2.waitKey(30) & 0xFF == ord('q'):
            break

    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
