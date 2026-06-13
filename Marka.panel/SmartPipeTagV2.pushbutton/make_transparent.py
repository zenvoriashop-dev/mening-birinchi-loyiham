import sys
from PIL import Image

def make_transparent(file_path):
    img = Image.open(file_path)
    img = img.convert("RGBA")
    datas = img.getdata()

    # Get the background color from top-left pixel
    bg_color = datas[0]
    
    # Threshold for transparency (since image might have anti-aliasing artifacts)
    threshold = 50
    
    newData = []
    for item in datas:
        # Check if the pixel is close to background color
        if (abs(item[0] - bg_color[0]) < threshold and 
            abs(item[1] - bg_color[1]) < threshold and 
            abs(item[2] - bg_color[2]) < threshold):
            newData.append((255, 255, 255, 0)) # Fully transparent
        else:
            newData.append(item)

    img.putdata(newData)
    img.save(file_path, "PNG")

if __name__ == '__main__':
    make_transparent('icon.png')
