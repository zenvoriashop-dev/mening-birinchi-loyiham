$path = "s:\ANtigravity scriptts\prompt script\marka skript\SmartTagger.extension\SmartTagger.tab\Tags.panel\SmartPipeTagV2.pushbutton\icon.png"
Add-Type -AssemblyName System.Drawing
$bmp = New-Object System.Drawing.Bitmap($path)
$color = $bmp.GetPixel(0,0)
$bmp.MakeTransparent($color)
$out = "s:\ANtigravity scriptts\prompt script\marka skript\SmartTagger.extension\SmartTagger.tab\Tags.panel\SmartPipeTagV2.pushbutton\icon_transparent.png"
$bmp.Save($out, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
Remove-Item $path
Rename-Item $out -NewName "icon.png"
