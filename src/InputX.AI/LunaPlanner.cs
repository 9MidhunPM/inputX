using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;
using InputX.Core;

namespace InputX.AI;

public sealed class LunaPlanner(HttpClient client,IClock clock,Func<string?> credential) : IPlanner
{
    private const int MaxReply=262144;
    private readonly Queue<long> calls=new();
    private int busy, total;
    private long tokens;
    public int Calls => Volatile.Read(ref total);
    public long Tokens => Interlocked.Read(ref tokens);
    public bool Available => !string.IsNullOrWhiteSpace(credential());

    private static string Resource(string name)
    {
        using var stream=typeof(LunaPlanner).Assembly.GetManifestResourceStream(name) ??
            throw new InvalidDataException("Missing contract.");
        using var reader=new StreamReader(stream);
        return reader.ReadToEnd();
    }

    private static object Body(Payload p)
    {
        var parts=new List<object> { new { type="input_text",text=p.Text } };
        if (!p.Png.IsEmpty) parts.Add(new { type="input_image",image_url="data:image/png;base64,"+Convert.ToBase64String(p.Png.AsSpan()) });
        if (p.Task==Analysis.Decide) return Decisions.Body([..parts],p.After,p.Facing);
        var schemaName=p.Task switch { Analysis.Discover=>"discovery",Analysis.Arrange=>"board",Analysis.Navigate=>"navigation",_=>"suggestion" };
        using var schema=JsonDocument.Parse(Resource(schemaName+".schema.json"));
        return new
        {
            model="gpt-6-luna",store=false,
            instructions=Resource(schemaName+".v1.txt"),
            input=new[] {new {role="user",content=parts}},
            text=new {format=new {type="json_schema",name="inputx_"+schemaName,strict=true,schema=schema.RootElement.Clone()}}
        };
    }

    public async Task<Answer> PlanAsync(Payload reviewed,CancellationToken token)
    {
        if (!reviewed.TakeConsent()) return new(Problem.Consent);
        if (token.IsCancellationRequested) return new(Problem.Cancelled);
        if (Interlocked.CompareExchange(ref busy,1,0)!=0) return new(Problem.Busy);
        try
        {
            var key=credential();
            if (string.IsNullOrWhiteSpace(key) || key.Any(char.IsWhiteSpace)) return new(Problem.Access);
            var now=clock.Milliseconds;
            while (calls.TryPeek(out var first) && now-first>=60000) calls.Dequeue();
            if (calls.Count>=10 || total>=40) return new(Problem.Limit);
            using var deadline=CancellationTokenSource.CreateLinkedTokenSource(token);
            deadline.CancelAfter(TimeSpan.FromSeconds(reviewed.Task switch
            { Analysis.Discover=>25, Analysis.Navigate=>16, Analysis.Decide=>6, _=>12 }));
            using var message=new HttpRequestMessage(HttpMethod.Post,reviewed.Task==Analysis.Decide ?
                "https://api.openai.com/v1/decisions" : "https://api.openai.com/v1/responses");
            message.Headers.Authorization=new AuthenticationHeaderValue("Bearer",key);
            message.Content=JsonContent.Create(Body(reviewed));
            deadline.Token.ThrowIfCancellationRequested();
            calls.Enqueue(now);
            Interlocked.Increment(ref total);
            using var response=await client.SendAsync(message,HttpCompletionOption.ResponseHeadersRead,deadline.Token).ConfigureAwait(false);
            deadline.Token.ThrowIfCancellationRequested();
            if (!response.IsSuccessStatusCode) return new(response.StatusCode switch
            {
                HttpStatusCode.Unauthorized or HttpStatusCode.Forbidden=>Problem.Access,
                HttpStatusCode.BadRequest or HttpStatusCode.NotFound or HttpStatusCode.UnprocessableEntity=>Problem.Rejected,
                HttpStatusCode.TooManyRequests=>Problem.Limit,
                _=>Problem.Offline
            });
            if (response.Content.Headers.ContentLength>MaxReply) return new(Problem.Invalid);
            await using var stream=await response.Content.ReadAsStreamAsync(deadline.Token).ConfigureAwait(false);
            var bytes=new byte[MaxReply+1];
            int size=0,n;
            while ((n=await stream.ReadAsync(bytes.AsMemory(size),deadline.Token).ConfigureAwait(false))!=0)
            {
                size+=n;
                if (size>MaxReply) return new(Problem.Invalid);
            }
            var answer=Parse(bytes.AsMemory(0,size),reviewed);
            deadline.Token.ThrowIfCancellationRequested();
            return answer;
        }
        catch (OperationCanceledException) { return new(token.IsCancellationRequested?Problem.Cancelled:Problem.Timeout); }
        catch (Exception e) when (e is HttpRequestException or IOException) { return new(Problem.Offline); }
        catch (Exception e) when (e is JsonException or InvalidDataException or InvalidOperationException or KeyNotFoundException or FormatException or ArgumentException)
        { return new(Problem.Invalid); }
        finally { Volatile.Write(ref busy,0); }
    }

    private Answer Parse(ReadOnlyMemory<byte> data,Payload p)
    {
        using var doc=JsonDocument.Parse(data,new JsonDocumentOptions { AllowDuplicateProperties=false,MaxDepth=18 });
        var root=doc.RootElement;
        if (root.TryGetProperty("usage",out var usage) && usage.ValueKind==JsonValueKind.Object &&
            usage.TryGetProperty("total_tokens",out var count) && count.TryGetInt32(out var used) && used>=0)
            Interlocked.Add(ref tokens,used);
        if (p.Task==Analysis.Decide) return new(Decision:Decisions.Parse(root,p.After!="none",p.Facing));
        if (root.GetProperty("status").GetString()!="completed" ||
            root.TryGetProperty("error",out var error) && error.ValueKind!=JsonValueKind.Null) return new(Problem.Invalid);
        string? text=null;
        foreach (var output in root.GetProperty("output").EnumerateArray())
        {
            var type=output.GetProperty("type").GetString();
            if (type=="reasoning") continue;
            if (type!="message" || text!=null || output.GetProperty("role").GetString()!="assistant" ||
                output.GetProperty("status").GetString()!="completed") return new(Problem.Invalid);
            var content=output.GetProperty("content");
            if (content.GetArrayLength()!=1 || content[0].GetProperty("type").GetString()!="output_text") return new(Problem.Invalid);
            text=content[0].GetProperty("text").GetString();
            if (string.IsNullOrWhiteSpace(text)) return new(Problem.Invalid);
        }
        if (text==null) return new(Problem.Invalid);
        return p.Task switch
        {
            Analysis.Navigate=>new(Plan:Drafts.Navigate(text,p.Ids)),
            Analysis.Discover=>new(Discovery:Drafts.Discover(text)),
            Analysis.Arrange=>new(Board:Drafts.Arrange(text,p.Ids)),
            _=>new(Advice:Drafts.Suggest(text,p.Ids,p.Task==Analysis.Explain))
        };
    }
}
