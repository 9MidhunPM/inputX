namespace InputX.Core;

/// Median camera response in fractions of a viewport per relative mouse unit.
/// The first correction doubles as the sensitivity measurement for this command.
public sealed class CameraCalibration
{
    private readonly Queue<double> samples=[];
    public const double Center=.032;
    public bool Calibrated=>samples.Count>=2;
    public int Nudge(double offset)
    {
        if (!double.IsFinite(offset) || Math.Abs(offset)<=(samples.Count>0 ? Center/4 : Center)) return 0;
        if (samples.Count==0) return Math.Sign(offset)*6;
        double gain=samples.Order().ElementAt(samples.Count/2);
        int step=(int)Math.Floor(Math.Min(.046,Math.Abs(offset)*.8)/gain);
        return Math.Sign(offset)*Math.Clamp(step,1,48);
    }

    public bool Accept(int units,SceneMotion observed)
    {
        if (units==0 || !double.IsFinite(observed.X) || !double.IsFinite(observed.Y) ||
            Math.Sign(units)==Math.Sign(observed.X) || Math.Abs(observed.X) is <.0015 or >.083 ||
            Math.Abs(observed.Y)>.038 || observed.Inliers<4) return false;
        double gain=Math.Abs(observed.X/units);
        if (samples.Count>0 && gain/samples.Average() is <.32 or >2.9) return false;
        if (samples.Count==4) samples.Dequeue();
        samples.Enqueue(gain);
        return true;
    }
}

/// Fit one local translation and scale from several distinct image patches.
/// No assumption about the renderer, object type, screen layout or world units.
public sealed record SceneMotion(double X,double Y,double Scale,int Inliers)
{
    public VisualPlan Update(VisualPlan plan)
    {
        var origin=plan.Anchor;
        var point=new Mark(origin.U+X,origin.V+Y);
        double U(double x)=>Math.Clamp(point.U+(x-origin.U)*Scale,0,1);
        double V(double y)=>Math.Clamp(point.V+(y-origin.V)*Scale,0,1);
        var b=plan.Box;
        return plan with {Anchor=point,Box=new(U(b.Left),V(b.Top),U(b.Right),V(b.Bottom))};
    }

    private const int Radius=8, Samples=81;
    private readonly record struct Pair(double X,double Y,double Dx,double Dy);
    private sealed record Gray(int W,int H,byte[] Data)
    {
        public static Gray From(Frame frame)
        {
            double fit=Math.Min(1,Math.Min(560d/frame.Width,400d/frame.Height));
            int width=(int)Math.Round(frame.Width*fit),height=(int)Math.Round(frame.Height*fit);
            var data=new byte[width*height];
            var pixels=frame.Pixels;
            int sample=Math.Min(3,Math.Max(1,(int)(1/fit)));
            for(int y=0;y<height;y++)
            for(int x=0;x<width;x++)
            {
                int u=Math.Min(frame.Width-sample,(int)((x+.5)*frame.Width/width)-sample/2);
                int v=Math.Min(frame.Height-sample,(int)((y+.5)*frame.Height/height)-sample/2);
                int sum=0;
                for(int j=0;j<sample;j++)
                {
                    int i=4*((v+j)*frame.Width+u);
                    for(int k=0;k<sample;k++,i+=4) sum+=pixels[i]+2*pixels[i+1]+pixels[i+2];
                }
                data[y*width+x]=(byte)(sum/(4*sample*sample));
            }
            return new(width,height,data);
        }

        // Prefer corners to plain edges. Spread them across the subject rather than one textured cluster.
        public Pixel[] Features(NormalBox box)
        {
            int left=Math.Max(12,(int)(box.Left*W)),right=Math.Min(W-12,(int)(box.Right*W));
            int top=Math.Max(12,(int)(box.Top*H)),bottom=Math.Min(H-12,(int)(box.Bottom*H));
            if (right-left<10 || bottom-top<12) return [];
            int nx=Math.Clamp((right-left)/12,2,4),ny=Math.Clamp((bottom-top)/12,3,5);
            List<Pixel> points=[];
            for(int row=0;row<ny;row++)
            for(int col=0;col<nx;col++)
            {
                Pixel best=default;
                int energy=0;
                int y1=top+(row+1)*(bottom-top)/ny,x1=left+(col+1)*(right-left)/nx;
                for(int y=top+row*(bottom-top)/ny;y<y1;y+=3)
                for(int x=left+col*(right-left)/nx;x<x1;x+=3)
                {
                    int h=0,v=0;
                    for(int j=-5;j<=5;j+=2)
                    for(int i=-5;i<=5;i+=2)
                    {
                        int p=(y+j)*W+x+i;
                        h+=Math.Abs(Data[p+1]-Data[p-1]);
                        v+=Math.Abs(Data[p+W]-Data[p-W]);
                    }
                    int score=Math.Min(h,v)+Math.Max(h,v)/5;
                    if (score<=Math.Max(135,energy) || points.Any(p=>Math.Abs(p.X-x)<6 && Math.Abs(p.Y-y)<6)) continue;
                    energy=score;
                    best=new(x,y);
                }
                if (energy>0) points.Add(best);
            }
            return [..points];
        }
    }

    private static Pair? Find(Gray a,Gray b,Pixel feature,Mark anchor,bool walking)
    {
        int x=feature.X,y=feature.Y;
        Span<int> patch=stackalloc int[Samples];
        int sum=0,squares=0,n=0;
        for(int j=-Radius;j<=Radius;j+=2)
        for(int i=-Radius;i<=Radius;i+=2)
        {
            int p=a.Data[(y+j)*a.W+x+i];
            patch[n++]=p;
            sum+=p;
            squares+=p*p;
        }
        double norm=Samples*squares-sum*sum;
        if (norm<Samples*Samples*36) return null;
        int rx=(int)(a.W*(walking?.065:.09))+3,ry=(int)(a.H*(walking?.10:.044))+3;
        double best=.72,second=-1;
        int bx=0,by=0;
        Span<int> offsets=stackalloc int[Samples];
        // Evaluate alternate magnifications only when a high quality unit-scale match is unavailable.
        foreach(double zoom in walking ? WalkingScales : TurningScales)
        {
            if (zoom!=1 && best>.94) break;
            n=0;
            for(int j=-Radius;j<=Radius;j+=2)
            for(int i=-Radius;i<=Radius;i+=2)
                offsets[n++]=(int)Math.Round(j*zoom)*a.W+(int)Math.Round(i*zoom);
            const int edge=11;
            for(int v=Math.Max(edge,y-ry);v<=Math.Min(a.H-edge-1,y+ry);v++)
            for(int u=Math.Max(edge,x-rx);u<=Math.Min(a.W-edge-1,x+rx);u++)
            {
                int origin=v*a.W+u,mag=0,total=0,product=0;
                for(int k=0;k<Samples;k++)
                {
                    int val=b.Data[origin+offsets[k]];
                    total+=val;
                    mag+=val*val;
                    product+=patch[k]*val;
                }
                double variation=Samples*mag-total*total;
                if (variation<Samples*Samples*36) continue;
                double score=(Samples*product-sum*total)/Math.Sqrt(norm*variation);
                if (score<.72) continue;
                bool distinct=Math.Abs(u-bx)>3 || Math.Abs(v-by)>3;
                if (score>best)
                {
                    if (distinct) second=Math.Max(second,best);
                    best=score;
                    bx=u;
                    by=v;
                }
                else if (distinct) second=Math.Max(second,score);
            }
        }
        if (best<.78 || best-second<.044) return null;
        return new(x-anchor.U*a.W,y-anchor.V*a.H,bx-x,by-y);
    }

    private static readonly double[] WalkingScales=[1,1.12,1.24];
    private static readonly double[] TurningScales=[1,.91];

    public static SceneMotion? Measure(Frame before,Frame after,VisualPlan subject,bool walking,CancellationToken token=default)
    {
        if (before.Lease!=after.Lease || before.Id>=after.Id || before.Timestamp>after.Timestamp ||
            before.ScreenOrigin!=after.ScreenOrigin || before.Bounds!=after.Bounds || before.Width<96 || before.Height<64)
            return null;
        var a=Gray.From(before);
        var b=Gray.From(after);
        var features=a.Features(subject.Box);
        if (features.Length<4) return null;
        var pairs=new Pair?[features.Length];
        Parallel.For(0,features.Length,new ParallelOptions {CancellationToken=token,MaxDegreeOfParallelism=4},
            i=>pairs[i]=Find(a,b,features[i],subject.Anchor,walking));
        var data=pairs.OfType<Pair>().ToArray();
        if (data.Length<4 || data.Length<features.Length*.32) return null;

        // Pairs vote for a shared shift and magnification. Reject unrelated motion and cuts.
        Pair[] best=[];
        foreach(var p in data)
        foreach(var q in data)
        {
            double u=q.X-p.X,v=q.Y-p.Y;
            double energy=u*u+v*v;
            if (energy<100) continue;
            double scale=((q.Dx-p.Dx)*u+(q.Dy-p.Dy)*v)/energy;
            if (scale<-.14 || scale>(walking?.36:.13)) continue;
            double dx=p.Dx-scale*p.X,dy=p.Dy-scale*p.Y;
            var keep=data.Where(t=>Math.Abs(t.Dx-scale*t.X-dx)<=2.8 && Math.Abs(t.Dy-scale*t.Y-dy)<=2.8).ToArray();
            if (keep.Length>best.Length) best=keep;
        }
        if (best.Length<4 || best.Length<data.Length*.6) return null;
        double mx=best.Average(p=>p.X),my=best.Average(p=>p.Y);
        double spread=best.Sum(p=>(p.X-mx)*(p.X-mx)+(p.Y-my)*(p.Y-my));
        if (spread<80*best.Length) return null;
        double growth=best.Sum(p=>(p.X-mx)*p.Dx+(p.Y-my)*p.Dy)/spread;
        if (growth<-.15 || growth>(walking?.38:.15)) return null;
        return new((best.Average(p=>p.Dx)-growth*mx)/a.W,(best.Average(p=>p.Dy)-growth*my)/a.H,1+growth,best.Length);
    }
}
