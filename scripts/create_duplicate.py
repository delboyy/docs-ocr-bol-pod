from PIL import Image, ImageDraw, ImageFont

# Create a duplicate receipt (slightly different)
img = Image.new('RGB', (400, 600), color='white')
draw = ImageDraw.Draw(img)

try:
    font = ImageFont.truetype('/System/Library/Fonts/Arial.ttf', 20)
    font_small = ImageFont.truetype('/System/Library/Fonts/Arial.ttf', 14)
except:
    font = ImageFont.load_default()
    font_small = ImageFont.load_default()

draw.text((20, 20), 'Test Vendor', fill='black', font=font)
draw.text((20, 60), '456 Oak Street', fill='black', font=font_small)
draw.text((20, 100), 'Date: 2025-01-17', fill='black', font=font_small)
draw.line((20, 140, 380, 140), fill='black', width=2)
draw.text((20, 160), 'Product A       $30.00', fill='black', font=font_small)
draw.text((20, 190), 'Product B       $20.00', fill='black', font=font_small)
draw.line((20, 230, 380, 230), fill='black', width=2)
draw.text((20, 260), 'Total: AED 50.00', fill='black', font=font)

img.save('tests/fixtures/sample_duplicate_receipt.png')
print('Created sample_duplicate_receipt.png')
