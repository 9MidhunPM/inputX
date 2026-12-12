using InputX.Core;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;
using Frame = InputX.Core.Frame;

namespace InputX.App;

internal static class Still
{
    public static BitmapSource Bitmap(Frame source,RectI area,IReadOnlyList<RectI> masks)
    {
        var data=source.Crop(area,masks);
        try
        {
            var result=BitmapSource.Create(area.Width,area.Height,96,96,PixelFormats.Bgr32,null,data,4*area.Width);
            result.Freeze();
            return result;
        }
        finally { Array.Clear(data); }
    }

    public static byte[] Png(BitmapSource bitmap)
    {
        double scale=Math.Min(1d,1280d/Math.Max(bitmap.PixelWidth,bitmap.PixelHeight));
        for(int pass=0;pass<2;pass++)
        {
            BitmapSource small=scale==1 ? bitmap : new TransformedBitmap(bitmap,new ScaleTransform(scale,scale));
            using var buffer=new MemoryStream();
            var encoder=new PngBitmapEncoder();
            encoder.Frames.Add(BitmapFrame.Create(small));
            encoder.Save(buffer);
            if (buffer.Length<=Payload.MaxPngBytes) return buffer.ToArray();

            // A busy view can exceed the cap even when its longest edge fits.
            // Preserve the complete field of view and budget for four bytes per pixel plus overhead.
            Array.Clear(buffer.GetBuffer());
            scale=Math.Min(scale*.9,Math.Sqrt(Payload.MaxPngBytes*.95/(4d*bitmap.PixelWidth*bitmap.PixelHeight)));
        }
        throw new InvalidDataException("The picture is too large for analysis.");
    }

    public static Image Preview(Payload payload,double height)
    {
        using var stream=new MemoryStream(payload.Png.ToArray());
        var image=BitmapFrame.Create(stream,BitmapCreateOptions.None,BitmapCacheOption.OnLoad);
        image.Freeze();
        return new Image { Source=image,MaxHeight=height,Stretch=Stretch.Uniform,Margin=new(6) };
    }

    public static Viewbox Surface(BitmapSource bitmap, Action<Pixel>? select=null, Pixel? marker=null, RectI? box=null)
    {
        int w=bitmap.PixelWidth,h=bitmap.PixelHeight;
        var grid=new Canvas { Width=w,Height=h,ClipToBounds=true,Background=Brushes.Black };
        grid.Children.Add(new Image { Source=bitmap,Width=w,Height=h,Stretch=Stretch.Fill });
        if (box is RectI area)
        {
            var outline=new Rectangle { Width=area.Width, Height=area.Height, Stroke=Brushes.Cyan,
                StrokeThickness=Math.Max(3,w/260d),Fill=Ui.Color("#2520C5C2") };
            Canvas.SetLeft(outline,area.X);
            Canvas.SetTop(outline,area.Y);
            grid.Children.Add(outline);
        }
        if (marker is Pixel pt)
        {
            double radius=Math.Max(12,w/36d);
            foreach (var color in new[]{ Brushes.Black, Brushes.Gold })
            {
                var ring=new Ellipse { Width=radius*2,Height=radius*2,Stroke=color,StrokeThickness=radius*(color==Brushes.Black ? .26 : .13) };
                Canvas.SetLeft(ring,pt.X-radius);
                Canvas.SetTop(ring,pt.Y-radius);
                grid.Children.Add(ring);
            }
        }
        if (select!=null)
        {
            grid.Cursor=System.Windows.Input.Cursors.Cross;
            grid.MouseLeftButtonUp+=(_,e)=>
            {
                e.Handled=true;
                var pos=e.GetPosition(grid);
                if (pos.X>=0 && pos.Y>=0 && pos.X<w && pos.Y<h) select(new((int)pos.X,(int)pos.Y));
            };
        }
        return new Viewbox { Child=grid,MaxHeight=340,Stretch=Stretch.Uniform,Margin=new(6) };
    }
}
