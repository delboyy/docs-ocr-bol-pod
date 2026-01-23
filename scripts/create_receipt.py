from PIL import Image, ImageDraw, ImageFont

# Create a simple receipt image
img = Image.new('RGB', (400, 600), color='white')
draw = ImageDraw.Draw(img)

try:
    font = ImageFont.truetype('/System/Library/Fonts/Arial.ttf', 20)
    font_small = ImageFont.truetype('/System/Library/Fonts/Arial.ttf', 14)
except:
    font = ImageFont.load_default()
    font_small = ImageFont.load_default()

draw.text((20, 20), 'Test Vendor', fill='black', font=font)
draw.text((20, 60), '123 Main St', fill='black', font=font_small)
draw.text((20, 100), 'Date: 2025-01-16', fill='black', font=font_small)
draw.line((20, 140, 380, 140), fill='black', width=2)
draw.text((20, 160), 'Item 1          $25.00', fill='black', font=font_small)
draw.text((20, 190), 'Item 2          $25.00', fill='black', font=font_small)
draw.line((20, 230, 380, 230), fill='black', width=2)
draw.text((20, 260), 'Total: AED 50.00', fill='black', font=font)

img.save('tests/fixtures/sample_receipt_simple.png')
print('Created sample_receipt_simple.png')
