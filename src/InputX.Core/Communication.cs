namespace InputX.Core;

public static class Communication
{
    public static Tile? Resolve(string input,IEnumerable<Tile> choices)
    {
        if (!SafeJson.Text(input,300)) return null;
        var phrase=SafeJson.Phrase(input);
        var matches=choices.Where(a=>a.Verified && (SafeJson.Phrase(a.Label)==phrase ||
            a.Aliases.Any(alias=>SafeJson.Phrase(alias)==phrase))).Take(2).ToArray();
        return matches.Length==1 ? matches[0] : null;
    }

    public static Tile? Prompt(RowDraft observation,IEnumerable<Tile> choices)
    {
        var meaning=Resolve(observation.Label,choices);
        return meaning!=null && observation.Candidate==meaning.Binding.Code ? meaning : null;
    }
}

public sealed class ScanCycle<T> where T:class
{
    private T[] choices=[];
    private int index;
    private bool held;
    public T? Current => choices.Length==0 ? null : choices[index];
    public void Set(IEnumerable<T> values) { choices=values.ToArray(); index=0; }
    public void Tick() { if (!held && choices.Length!=0) index=(index+1)%choices.Length; }
    public T? Press()
    {
        if (held) return null;
        held=true;
        return Current;
    }
    public void Release() => held=false;
}

public sealed record Heard(string Text,float Confidence);
public interface ISpeechRecognizer
{
    Task<Heard?> ListenAsync(IEnumerable<string> phrases,bool commandsOnly,CancellationToken token);
    void Finish();
}

public interface INarrator
{
    Task ReadAsync(string text,CancellationToken token);
}

public sealed class SpeechGate
{
    private long attempt;
    private bool listening;
    public long Listen(bool narrating)
    {
        listening=!narrating;
        return ++attempt;
    }
    public bool Accept(long id,Heard? heard,bool narrating)
    {
        if (id!=attempt || !listening) return false;
        listening=false;
        return !narrating && heard is { Confidence:>=.78f and <=1f } && SafeJson.Text(heard.Text,300);
    }
    public void Cancel() { listening=false; ++attempt; }
}
