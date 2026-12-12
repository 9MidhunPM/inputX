namespace InputX.Core;

public readonly record struct Pixel(int X,int Y);
public static class Projection
{
    public static Pixel? FromPreview(RectI visible,RectI source,int x,int y)
    {
        if (!visible.Contains(x,y) || source.Width<=0 || source.Height<=0) return null;
        return new(source.X+(int)(((long)x-visible.X)*source.Width/visible.Width),
            source.Y+(int)(((long)y-visible.Y)*source.Height/visible.Height));
    }
    public static RectI Between(Pixel a,Pixel b) => new(Math.Min(a.X,b.X),Math.Min(a.Y,b.Y),
        Math.Abs(a.X-b.X)+1,Math.Abs(a.Y-b.Y)+1);
    public static bool Inside(this RectI region,RectI bounds) => region.Width>0 && region.Height>0 &&
        bounds.Contains(region.X,region.Y) && (long)region.X+region.Width <= (long)bounds.X+bounds.Width &&
        (long)region.Y+region.Height <= (long)bounds.Y+bounds.Height;
}

public interface IFrameSource
{
    Task<Frame> CaptureAsync(TargetLease selected,CancellationToken token);
}

/// One owned, uncompressed BGRA still. Pixel coordinates are relative to this frame.
public sealed class Frame : IDisposable
{
    private readonly byte[] pixels;
    private bool disposed;
    public TargetLease Lease { get; }
    public long Id { get; }
    public long Timestamp { get; }
    public int Width { get; }
    public int Height { get; }
    public Pixel? ScreenOrigin { get; }
    public RectI Bounds => new(0,0,Width,Height);
    public ReadOnlySpan<byte> Pixels => !disposed ? pixels : throw new ObjectDisposedException(nameof(Frame));

    public Frame(TargetLease lease,long id,long timestamp,int width,int height,byte[] bgra,Pixel? screenOrigin=null)
    {
        SafeJson.Require(width>0 && height>0 && (long)width*height<=24_000_000 && bgra.Length==width*height*4,"Check the frame dimensions.");
        (Lease,Id,Timestamp,Width,Height,pixels,ScreenOrigin)=(lease,id,timestamp,width,height,bgra,screenOrigin);
    }

    public bool Fresh(TargetLease lease,long now) => !disposed && Lease==lease && now-Timestamp is >=0 and <=250;
    public byte[] Crop(RectI rect,IReadOnlyList<RectI> masks)
    {
        ObjectDisposedException.ThrowIf(disposed,this);
        SafeJson.Require(rect.Inside(Bounds) && masks.Count<=24 && masks.All(m=>m.Inside(Bounds)), "Choose an area inside the picture.");
        var result=new byte[rect.Width*rect.Height*4];
        for (int y=0;y<rect.Height;y++)
            Buffer.BlockCopy(pixels,((rect.Y+y)*Width+rect.X)*4,result,y*rect.Width*4,rect.Width*4);
        foreach (var mask in masks)
        {
            int right=Math.Min(mask.X+mask.Width,rect.X+rect.Width), bottom=Math.Min(mask.Y+mask.Height,rect.Y+rect.Height);
            for (int y=Math.Max(rect.Y,mask.Y);y<bottom;y++)
            for (int x=Math.Max(rect.X,mask.X);x<right;x++)
            {
                int offset=((y-rect.Y)*rect.Width+x-rect.X)*4;
                result[offset]=result[offset+1]=result[offset+2]=0;
                result[offset+3]=255;
            }
        }
        return result;
    }

    public void Dispose() { if (!disposed) Array.Clear(pixels); disposed=true; }
}
