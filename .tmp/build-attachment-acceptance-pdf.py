from pathlib import Path

import pypdfium2
from reportlab.pdfgen import canvas

folder = Path(__file__).parent
target = folder / "Cardboard Attachment Test.pdf"
document = canvas.Canvas(str(target))
document.setTitle("Cardboard Package Attachment Test")
document.setFont("Helvetica-Bold", 18)
document.drawString(60, 770, "Cardboard Package Attachment Test")
document.setFont("Helvetica", 12)
document.drawString(60, 738, "This PDF verifies attachment round-trip integrity. No action is required.")
document.save()
pdf = pypdfium2.PdfDocument(target)
pdf[0].render(scale=1).to_pil().save(folder / "attachment-test-pdf-preview.png")
