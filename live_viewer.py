#!/usr/bin/env python3
"""
Live viewer for person detection with queue monitoring.
Shows detection results in real-time in an OpenCV window.
"""
import numpy as np
import time
import cv2
import argparse
import sys

# Import from person_detect
try:
    from openvino.runtime import Core
    _USE_RUNTIME = True
except Exception:
    try:
        from openvino.inference_engine import IENetwork, IECore
        _USE_RUNTIME = False
    except Exception:
        _USE_RUNTIME = None


class Queue:
    def __init__(self):
        self.queues = []

    def add_queue(self, points):
        self.queues.append(points)

    def check_coords(self, coords):
        d = {k+1: 0 for k in range(len(self.queues))}
        for coord in coords:
            for i, q in enumerate(self.queues):
                if coord[0] > q[0] and coord[2] < q[2]:
                    d[i+1] += 1
        return d


class PersonDetect:
    def __init__(self, model_name, device, threshold=0.60, fallback=False):
        self.fallback = bool(fallback)
        self.threshold = float(threshold)
        if not self.fallback:
            self.model_weights = model_name + '.bin'
            self.model_structure = model_name + '.xml'
            self.device = device
            self.use_runtime = _USE_RUNTIME

    def load_model(self):
        if self.fallback:
            self.hog = cv2.HOGDescriptor()
            self.hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
            return
        # OpenVINO loading omitted for brevity - use fallback mode

    def predict(self, image):
        if self.fallback:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            boxes, weights = self.hog.detectMultiScale(gray, winStride=(8,8), padding=(8,8), scale=1.05)
            out_coord = []
            for (x, y, w, h) in boxes:
                xmin, ymin, xmax, ymax = int(x), int(y), int(x + w), int(y + h)
                cv2.rectangle(image, (xmin, ymin), (xmax, ymax), (0, 255, 0), 2)
                out_coord.append([xmin, ymin, xmax, ymax])
            return out_coord, image
        return [], image


def main():
    parser = argparse.ArgumentParser(description='Live queue monitoring viewer')
    parser.add_argument('--video', required=True, help='Path to input video')
    parser.add_argument('--queue_param', default=None, help='Path to queue_param.npy')
    parser.add_argument('--max_people', type=int, default=2, help='Max people threshold')
    parser.add_argument('--threshold', type=float, default=0.60, help='Detection threshold')
    parser.add_argument('--speed', type=float, default=1.0, help='Playback speed multiplier')
    args = parser.parse_args()

    # Initialize detector
    pd = PersonDetect('dummy', 'CPU', args.threshold, fallback=True)
    pd.load_model()

    # Initialize queue
    queue = Queue()
    if args.queue_param:
        try:
            queue_param = np.load(args.queue_param)
            for q in queue_param:
                queue.add_queue(q)
                print(f"Loaded queue region: {q}")
        except Exception as e:
            print(f"Warning: Could not load queue param: {e}")

    # Open video
    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        print(f"Error: Cannot open video {args.video}")
        sys.exit(1)

    fps = cap.get(cv2.CAP_PROP_FPS)
    frame_delay = int((1000 / fps) / args.speed) if fps > 0 else 33
    
    print(f"Playing: {args.video}")
    print(f"FPS: {fps:.2f}, Speed: {args.speed}x")
    print("Press 'q' to quit, 'p' to pause/resume, 's' to step frame")
    
    paused = False
    frame_count = 0
    
    while True:
        if not paused:
            ret, frame = cap.read()
            if not ret:
                print("End of video - looping...")
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                continue
            
            frame_count += 1
            
            # Run detection
            coords, image = pd.predict(frame.copy())
            
            # Check queue occupancy
            num_people = queue.check_coords(coords)
            
            # Draw queue regions
            for q in queue.queues:
                cv2.rectangle(image, (q[0], q[1]), (q[2], q[3]), (255, 0, 0), 2)
            
            # Draw info overlay
            y_pixel = 25
            for k, v in num_people.items():
                out_text = f"Queue {k}: {v} people"
                if v >= args.max_people:
                    out_text += " [FULL]"
                    color = (0, 0, 255)  # Red for full
                else:
                    color = (0, 255, 0)  # Green
                cv2.putText(image, out_text, (15, y_pixel), 
                           cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
                y_pixel += 35
            
            # Frame counter
            cv2.putText(image, f"Frame: {frame_count}", (15, image.shape[0] - 15),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
            
            cv2.imshow('Queue Monitoring - Live View', image)
        
        # Handle keyboard input
        key = cv2.waitKey(frame_delay if not paused else 0) & 0xFF
        if key == ord('q'):
            break
        elif key == ord('p'):
            paused = not paused
            print("Paused" if paused else "Resumed")
        elif key == ord('s') and paused:
            # Step one frame
            ret, frame = cap.read()
            if ret:
                frame_count += 1
                coords, image = pd.predict(frame.copy())
                num_people = queue.check_coords(coords)
                for q in queue.queues:
                    cv2.rectangle(image, (q[0], q[1]), (q[2], q[3]), (255, 0, 0), 2)
                y_pixel = 25
                for k, v in num_people.items():
                    out_text = f"Queue {k}: {v} people"
                    if v >= args.max_people:
                        out_text += " [FULL]"
                        color = (0, 0, 255)
                    else:
                        color = (0, 255, 0)
                    cv2.putText(image, out_text, (15, y_pixel), 
                               cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
                    y_pixel += 35
                cv2.putText(image, f"Frame: {frame_count}", (15, image.shape[0] - 15),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
                cv2.imshow('Queue Monitoring - Live View', image)
    
    cap.release()
    cv2.destroyAllWindows()
    print(f"Processed {frame_count} frames")


if __name__ == '__main__':
    main()
