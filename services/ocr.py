from pathlib import Path
import io
import fitz
import pytesseract
from PIL import Image

def _ocr(image):
    return pytesseract.image_to_string(image, config="--psm 6")

def extract_text(path):
    path=Path(path); ext=path.suffix.lower()
    if ext==".pdf":
        doc=fitz.open(path); out=[]
        for page in doc:
            text=page.get_text("text").strip()
            if len(text)<30:
                pix=page.get_pixmap(matrix=fitz.Matrix(1.8,1.8),alpha=False)
                text=_ocr(Image.open(io.BytesIO(pix.tobytes("png"))))
            out.append(text)
        doc.close()
        return "\n\n".join(out)
    if ext in {".png",".jpg",".jpeg",".tif",".tiff",".webp"}:
        with Image.open(path) as im: return _ocr(im.convert("RGB"))
    raise ValueError("Unsupported file")
