import os
from pathlib import Path
from typing import Optional, Tuple, Any
from PIL import Image
import pdf2image


_paddle_ocr_instance = None
_surya_ocr_instance = None


def load_paddle_ocr():
    global _paddle_ocr_instance
    if _paddle_ocr_instance is None:
        from paddleocr import PaddleOCR
        _paddle_ocr_instance = PaddleOCR(
            use_angle_cls=False,
            lang='en',
            use_gpu=False,
            show_log=False,
            use_ppstructure=True,
        )
    return _paddle_ocr_instance


def load_surya():
    global _surya_ocr_instance
    if _surya_ocr_instance is None:
        from surya.ocr import run_ocr
        from surya.model.detection.model import load_model as load_det_model, load_processor as load_det_processor
        from surya.model.recognition.model import load_model as load_rec_model, load_processor as load_rec_processor
        _surya_ocr_instance = {
            'run_ocr': run_ocr,
            'load_det_model': load_det_model,
            'load_det_processor': load_det_processor,
            'load_rec_model': load_rec_model,
            'load_rec_processor': load_rec_processor,
        }
    return _surya_ocr_instance


def file_to_image(file_path: str, file_ext: Optional[str] = None) -> Image.Image:
    path = Path(file_path)
    if file_ext is None:
        file_ext = path.suffix.lower()
    
    if file_ext in ['.pdf']:
        images = pdf2image.convert_from_path(file_path, dpi=200)
        if not images:
            raise ValueError("Failed to convert PDF to images")
        return images[0]
    
    return Image.open(file_path).convert('RGB')


def extract_text_from_ocr(ocr_result: Any) -> dict:
    ocr_payload = {
        'text': '',
        'blocks': [],
        'tables': [],
        'confidence_avg': 0.0,
    }
    
    confidences = []
    
    if isinstance(ocr_result, list):
        for result in ocr_result:
            if isinstance(result, dict):
                if 'res' in result:
                    for line in result['res']:
                        if isinstance(line, dict) and 'text' in line:
                            text = line['text']
                            bbox = line.get('box', line.get('bbox', [0, 0, 0, 0]))
                            confidence = line.get('confidence', line.get('score', 1.0))
                            block_type = line.get('type', 'text')
                            
                            ocr_payload['blocks'].append({
                                'text': text,
                                'bbox': bbox if isinstance(bbox, (list, tuple)) else [0, 0, 0, 0],
                                'type': block_type,
                                'confidence': float(confidence),
                            })
                            confidences.append(confidence)
                            ocr_payload['text'] += text + '\n'
                
                if 'html' in result or 'markdown' in result:
                    table_data = {}
                    if 'html' in result:
                        table_data['html'] = result['html']
                    if 'markdown' in result:
                        table_data['markdown'] = result['markdown']
                    if table_data:
                        ocr_payload['tables'].append(table_data)
    
    if confidences:
        ocr_payload['confidence_avg'] = sum(confidences) / len(confidences)
    
    return ocr_payload
