
import numpy as np
import numpy as np
import time
try:
    # new OpenVINO Python API
    from openvino.runtime import Core
    _USE_RUNTIME = True
except Exception:
    # legacy API
    from openvino.inference_engine import IENetwork, IECore
    _USE_RUNTIME = False
import os
import cv2
import argparse
import sys
import csv


class Queue:
    '''
    Class for dealing with queues and worker zones
    '''
    def __init__(self):
        self.queues = []  # customer queue zones
        self.worker_zones = []  # worker zones (e.g., behind counter)

    def add_queue(self, points):
        self.queues.append(points)
    
    def add_worker_zone(self, points):
        self.worker_zones.append(points)

    def get_queues(self, image):
        for q in self.queues:
            x_min, y_min, x_max, y_max = q
            frame = image[y_min:y_max, x_min:x_max]
            yield frame

    def check_coords(self, coords):
        """
        Returns dict with:
        - customer counts per queue: {1: count, 2: count, ...}
        - worker_count: total workers detected
        """
        d = {k+1: 0 for k in range(len(self.queues))}
        d['worker_count'] = 0
        
        for coord in coords:
            # Check if person is a worker (in worker zones)
            is_worker = False
            for wz in self.worker_zones:
                # Check if center of bounding box is in worker zone
                center_x = (coord[0] + coord[2]) / 2
                center_y = (coord[1] + coord[3]) / 2
                if wz[0] <= center_x <= wz[2] and wz[1] <= center_y <= wz[3]:
                    d['worker_count'] += 1
                    is_worker = True
                    break
            
            # If not a worker, check if in customer queues
            if not is_worker:
                for i, q in enumerate(self.queues):
                    # Check if person overlaps with queue zone
                    center_x = (coord[0] + coord[2]) / 2
                    if q[0] <= center_x <= q[2] and q[1] <= coord[1] <= q[3]:
                        d[i+1] += 1
                        break
        return d


class PersonDetect:
    '''
    Class for the Person Detection Model.
    '''

    def __init__(self, model_name, device, threshold=0.60, fallback=False):
        self.model_weights = model_name + '.bin'
        self.model_structure = model_name + '.xml'
        self.device = device
        self.threshold = float(threshold)
        self.use_runtime = _USE_RUNTIME
        self.fallback = bool(fallback)
        # placeholders; real loading happens in load_model()
        self.model = None
        self.input_name = None
        self.input_shape = None
        self.output_name = None
        self.dsize = None

    def load_model(self):
        # If fallback is requested, initialize a simple OpenCV HOG person detector
        if self.fallback:
            # HOG + SVM people detector (no external model files required)
            self.hog = cv2.HOGDescriptor()
            self.hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
            # no dsize required for HOG; use frame size at runtime
            return

        # Load model using either runtime Core (new API) or IECore (legacy)
        if self.use_runtime:
            core = Core()
            # read and compile model
            try:
                self.model = core.read_model(model=self.model_structure, weights=self.model_weights)
            except Exception as e:
                raise ValueError(f"Could not read model: {e}")
            try:
                self.compiled_model = core.compile_model(self.model, device_name=self.device)
            except Exception:
                # fallback: compile on CPU if device name not accepted
                self.compiled_model = core.compile_model(self.model, device_name='CPU')

            # input/output metadata
            self.input_name = self.model.input(0).get_any_name()
            self.input_shape = self.model.input(0).shape
            self.output_name = self.model.output(0).get_any_name()
            self.dsize = (self.input_shape[3], self.input_shape[2])
        else:
            # legacy IECore path
            self.core = IECore()
            try:
                self.model = IENetwork(self.model_structure, self.model_weights)
            except Exception:
                raise ValueError("Could not Initialise the network. Have you entered the correct model path?")
            self.net = self.core.load_network(network=self.model, device_name=self.device, num_requests=1)
            self.input_name = next(iter(self.model.inputs))
            self.input_shape = self.model.inputs[self.input_name].shape
            self.output_name = next(iter(self.model.outputs))
            self.dsize = (self.input_shape[3], self.input_shape[2])
        return

    def predict(self, image):
        # If fallback detector is enabled, use OpenCV HOG person detector
        if self.fallback:
            # HOG works on grayscale images
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            # detectMultiScale parameters tuned for people detection
            boxes, weights = self.hog.detectMultiScale(gray, winStride=(8,8), padding=(8,8), scale=1.05)
            out_coord = []
            for (x, y, w, h) in boxes:
                xmin, ymin, xmax, ymax = int(x), int(y), int(x + w), int(y + h)
                cv2.rectangle(image, (xmin, ymin), (xmax, ymax), (0, 255, 0), 2)
                out_coord.append([xmin, ymin, xmax, ymax])
            return out_coord, image

        # preprocess the image for OpenVINO model
        p_image = self.preprocess_input(image)
        if self.use_runtime:
            # runtime compiled model: synchronous infer via infer_request
            infer_request = self.compiled_model.create_infer_request()
            infer_request.infer({self.input_name: p_image})
            try:
                # get output tensor data
                outputs = infer_request.get_output_tensor(0).data
            except Exception:
                # fallback: try fetching by output name
                outputs = infer_request.get_tensor(self.output_name).data
            coords = self.preprocess_outputs(outputs)
            return self.draw_outputs(coords, image)
        else:
            # legacy async path
            self.net.start_async(request_id=0, inputs={self.input_name: p_image})
            if self.net.requests[0].wait(-1) == 0:
                outputs = self.net.requests[0].outputs[self.output_name]
                coords = self.preprocess_outputs(outputs)
                return self.draw_outputs(coords, image)
            return [], image

    def draw_outputs(self, coords, image):
        out_coord = []
        height, width, channel = image.shape
        for x1, y1, x2, y2 in coords:
            xmin = int(x1 * width)
            ymin = int(y1 * height)
            xmax = int(x2 * width)
            ymax = int(y2 * height)
            cv2.rectangle(image, (xmin, ymin), (xmax, ymax), (255, 0, 0), 1)
            out_coord.append([xmin, ymin, xmax, ymax])
        return out_coord, image

    def preprocess_outputs(self, outputs):
        coords = []
        # outputs shape: [1, 1, N, 7] for detection models
        for box in outputs[0][0]:
            conf = box[2]
            if conf > self.threshold:
                coords.append(box[3:])
        return coords

    def preprocess_input(self, image):
        image = cv2.resize(image, (self.dsize))
        image = image.transpose((2, 0, 1))
        image = image.reshape(1, *image.shape)
        return image


def main(args):
    model = args.model
    device = args.device
    video_file = args.video
    max_people = args.max_people
    threshold = args.threshold
    output_path = args.output_path
    fallback = args.fallback

    start_model_load_time = time.time()
    pd = PersonDetect(model, device, threshold, fallback=fallback)
    pd.load_model()
    total_model_load_time = time.time() - start_model_load_time

    queue = Queue()

    try:
        queue_param = np.load(args.queue_param)
        for q in queue_param:
            queue.add_queue(q)
    except Exception:
        print("error loading queue param file")
    
    # Load worker zones if provided
    if args.worker_zones:
        try:
            worker_zones = np.load(args.worker_zones)
            for wz in worker_zones:
                queue.add_worker_zone(wz)
            print(f"Loaded {len(worker_zones)} worker zone(s)")
        except Exception as e:
            print(f"Warning: Could not load worker zones: {e}")

    try:
        cap = cv2.VideoCapture(video_file)
    except FileNotFoundError:
        print("Cannot locate video file: " + str(video_file))
        return
    except Exception as e:
        print("Something else went wrong with the video file: ", e)
        return

    initial_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    initial_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    video_len = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = int(cap.get(cv2.CAP_PROP_FPS)) if cap.get(cv2.CAP_PROP_FPS) > 0 else 1
    os.makedirs(output_path, exist_ok=True)
    # Try multiple codecs / containers until one works on this system
    out_video = None
    out_path_mp4 = os.path.join(output_path, 'output_video.mp4')
    out_path_avi = os.path.join(output_path, 'output_video.avi')
    fourcc_candidates = [('mp4', 'avc1', out_path_mp4), ('mp4', 'mp4v', out_path_mp4), ('avi', 'XVID', out_path_avi), ('avi', 'MJPG', out_path_avi)]
    for _container, codec, path in fourcc_candidates:
        try:
            fourcc = cv2.VideoWriter_fourcc(*codec)
            writer = cv2.VideoWriter(path, fourcc, fps, (initial_w, initial_h), True)
            if writer.isOpened():
                out_video = writer
                out_video_path = path
                break
            else:
                # release if partially opened
                try:
                    writer.release()
                except Exception:
                    pass
        except Exception:
            continue
    if out_video is None:
        print('Warning: Could not open a VideoWriter with common codecs. Output video will not be saved.')
        out_video_path = None

    counter = 0
    start_inference_time = time.time()

    # prepare CSV to log per-frame queue counts (frame_index, time_sec, queue_1, queue_2, ..., worker_count)
    csv_file = None
    try:
        csv_path = os.path.join(output_path, 'queue_counts.csv')
        csv_file = open(csv_path, 'w', newline='')
        csv_writer = csv.writer(csv_file)
        header = ['frame', 'time_sec'] + [f'queue_{i+1}' for i in range(len(queue.queues))] + ['worker_count']
        csv_writer.writerow(header)

        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break
            counter += 1

            coords, image = pd.predict(frame)
            if coords is None:
                coords = []
            print('Inference success')
            num_people = queue.check_coords(coords)
            print(f"Total People in frame = {len(coords)}")
            print(f"Customers in queues = {num_people}")
            print(f"Workers detected = {num_people.get('worker_count', 0)}")
            out_text = ""
            y_pixel = 25

            # Display customer queue counts
            for k, v in num_people.items():
                if k == 'worker_count':
                    continue  # skip worker count in queue display
                out_text += f"Customers in Queue {k}: {v} "
                if v >= int(max_people):
                    out_text += f"[FULL - Move to next Queue] "
                cv2.putText(image, out_text, (15, y_pixel), cv2.FONT_HERSHEY_COMPLEX, 1, (0, 255, 0), 2)
                out_text = ""
                y_pixel += 40
            
            # Display worker count
            worker_text = f"Workers: {num_people.get('worker_count', 0)}"
            cv2.putText(image, worker_text, (15, y_pixel), cv2.FONT_HERSHEY_COMPLEX, 1, (255, 0, 0), 2)
            
            if out_video is not None:
                out_video.write(image)

            # log counts for this frame (customers + workers)
            try:
                row = [counter, round(counter / float(fps) if fps else 0.0, 3)] + [num_people.get(i+1, 0) for i in range(len(queue.queues))] + [num_people.get('worker_count', 0)]
                csv_writer.writerow(row)
            except Exception:
                # ignore csv write errors to avoid breaking inference loop
                pass

        total_time = time.time() - start_inference_time
        total_inference_time = round(total_time, 1)
        actual_fps = counter / total_inference_time if total_inference_time > 0 else 0

        with open(os.path.join(output_path, 'stats.txt'), 'w') as f:
            f.write(str(total_inference_time) + '\n')
            f.write(str(actual_fps) + '\n')
            f.write(str(total_model_load_time) + '\n')

        # close csv file if open
        try:
            if csv_file:
                csv_file.close()
        except Exception:
            pass
        # release video writer if used
        try:
            if out_video is not None:
                out_video.release()
        except Exception:
            pass

        cap.release()
        # cv2.destroyAllWindows may raise if OpenCV was installed headless (no GUI support).
        try:
            cv2.destroyAllWindows()
        except Exception:
            pass
    except Exception as e:
        print("Could not run Inference: ", e)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--model', default='models/intel/person-detection-retail-0013/FP32/person-detection-retail-0013', help='Path to .xml/.bin model (without extension)')
    parser.add_argument('--device', default='CPU')
    parser.add_argument('--video', default=None)
    parser.add_argument('--queue_param', default=None)
    parser.add_argument('--worker_zones', default=None, help='Path to .npy file with worker zone coordinates')
    parser.add_argument('--output_path', default='/results')
    parser.add_argument('--max_people', default=2)
    parser.add_argument('--threshold', default=0.60)
    parser.add_argument('--fallback', action='store_true', help='Use OpenCV HOG fallback detector (no OpenVINO or model file required)')

    args = parser.parse_args()

    main(args)
    