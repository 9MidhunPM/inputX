namespace InputX.Core;

public static class PointGrid
{
    public static RectI Cell(RectI box,int row,int column,int count=3)
    {
        SafeJson.Require(count is >=2 and <=5 && box.Width>=count && box.Height>=count &&
            row>=0 && row<count && column>=0 && column<count,"Choose a grid cell.");
        int x=column*box.Width/count,y=row*box.Height/count;
        return new(box.X+x,box.Y+y,(column+1)*box.Width/count-x,(row+1)*box.Height/count-y);
    }
    public static Pixel Center(RectI box) => new(box.X+(box.Width-1)/2,box.Y+(box.Height-1)/2);
    public static RectI Around(RectI bounds,Pixel center,int width,int height)
    {
        width=Math.Min(width,bounds.Width);
        height=Math.Min(height,bounds.Height);
        return new(Math.Clamp(center.X-width/2,bounds.X,bounds.X+bounds.Width-width),
            Math.Clamp(center.Y-height/2,bounds.Y,bounds.Y+bounds.Height-height),width,height);
    }
}

public sealed record MatchResult(Pixel At,double Correlation,double Scale);
public interface ILocalTracker
{
    MatchResult? Match(Frame before,Frame after,Pixel point,int search,bool allowScale=false);
    bool Unchanged(Frame before,Frame after,Pixel point,long now);
}

/// Local normalized cross-correlation around a deliberately selected, distinct marker.
/// Failure is a request for a new observation. No action or motion is inferred here.
public sealed class PatchTracker : ILocalTracker
{
    private const int Radius=8,Side=2*Radius+1,Count=Side*Side;

    private static int Luma(ReadOnlySpan<byte> pixels,int index) =>
        (pixels[index]+2*pixels[index+1]+pixels[index+2])/4;

    private static bool Similar(Frame a,Frame b)
    {
        if (a.Lease!=b.Lease || a.Bounds!=b.Bounds || a.ScreenOrigin!=b.ScreenOrigin ||
            a.Id>=b.Id || a.Timestamp>b.Timestamp) return false;
        var left=a.Pixels;
        var right=b.Pixels;
        int samples=0,changed=0;
        for (int y=0;y<a.Height;y+=Math.Max(1,a.Height/24))
        for (int x=0;x<a.Width;x+=Math.Max(1,a.Width/32))
        {
            int index=(y*a.Width+x)*4;
            if (Math.Abs(Luma(left,index)-Luma(right,index))>35) changed++;
            samples++;
        }
        return changed<samples*.20;
    }

    public bool Unchanged(Frame before,Frame after,Pixel point,long now)
    {
        if (!after.Fresh(before.Lease,now)) return false;
        var match=Match(before,after,point,Math.Clamp(before.Width/24,12,52));
        return match is {Correlation:>=.96} && Math.Abs(match.At.X-point.X)<=1 && Math.Abs(match.At.Y-point.Y)<=1;
    }

    public MatchResult? Match(Frame before,Frame after,Pixel point,int search,bool allowScale=false)
    {
        if (search is <1 or >128 || !Similar(before,after)) return null;
        int step=Math.Clamp(before.Width/600,1,3),radius=Radius*step;
        if (point.X<radius || point.Y<radius || point.X+radius>=before.Width || point.Y+radius>=before.Height) return null;
        var source=before.Pixels;
        var target=after.Pixels;
        Span<double> patch=stackalloc double[Count];
        double sum=0;
        int i=0;
        for(int y=-radius;y<=radius;y+=step)
        for(int x=-radius;x<=radius;x+=step)
        {
            double v=Luma(source,((point.Y+y)*before.Width+point.X+x)*4);
            sum+=v;
            patch[i++]=v;
        }
        double energy=0;
        for(i=0;i<Count;i++)
        {
            patch[i]-=sum/Count;
            energy+=patch[i]*patch[i];
        }
        if (energy<Count*100) return null;
        double best=-1;
        Pixel found=default;
        double scale=1;
        List<(int X,int Y,double Score)> contenders=[];
        int dy=Math.Min(search,32);
        foreach (double zoom in allowScale ? new[]{1.0,1.10,1.20} : new[]{1.0})
        {
            int extent=(int)Math.Ceiling(radius*zoom);
            var offsets=new int[Count];
            i=0;
            for(int y=-radius;y<=radius;y+=step)
            for(int x=-radius;x<=radius;x+=step)
                offsets[i++]=((int)Math.Round(y*zoom)*before.Width+(int)Math.Round(x*zoom))*4;
            for(int y=Math.Max(extent,point.Y-dy);y<=Math.Min(after.Height-extent-1,point.Y+dy);y++)
            for(int x=Math.Max(extent,point.X-search);x<=Math.Min(after.Width-extent-1,point.X+search);x++)
            {
                int baseIndex=(y*after.Width+x)*4;
                double dot=0,norm=0,mean=0;
                for(i=0;i<Count;i++)
                {
                    double v=Luma(target,baseIndex+offsets[i]);
                    mean+=v;
                    norm+=v*v;
                    dot+=v*patch[i];
                }
                norm-=mean*mean/Count;
                if (norm<Count*100) continue;
                double score=dot/Math.Sqrt(norm*energy);
                if (score>.76) contenders.Add((x,y,score));
                if (score<=best) continue;
                best=score;
                found=new(x,y);
                scale=zoom;
            }
        }
        if (best<.90 || contenders.Any(c=>c.Score>best-.12 && (Math.Abs(c.X-found.X)>2 || Math.Abs(c.Y-found.Y)>2))) return null;
        return new(found,best,scale);
    }
}
