using System.Speech.Recognition;
using System.Speech.Synthesis;
using InputX.Core;

namespace InputX.Windows;

/// Windows desktop speech uses only recognizers and voices already installed by the user.
public sealed class LocalSpeech : ISpeechRecognizer, INarrator
{
    private SpeechRecognitionEngine? listening;
    private int busy;
    public Task<Heard?> ListenAsync(IEnumerable<string> phrases,bool commandsOnly,CancellationToken token) =>
        Task.Run(async ()=>
        {
            if (Interlocked.Exchange(ref busy,1)!=0) return null;
            try
            {
                using var stop=CancellationTokenSource.CreateLinkedTokenSource(token);
                stop.CancelAfter(TimeSpan.FromSeconds(8));
                using var engine=new SpeechRecognitionEngine();
                var words=new Choices(phrases.Distinct().Take(600).ToArray());
                var grammar=new GrammarBuilder { Culture=engine.RecognizerInfo.Culture };
                grammar.Append(words);
                engine.LoadGrammar(new Grammar(grammar));
                if (!commandsOnly)
                {
                    try { engine.LoadGrammar(new DictationGrammar()); }
                    catch (InvalidOperationException) { /* Installed recognizer supports commands only. */ }
                }
                var done=new TaskCompletionSource<Heard?>(TaskCreationOptions.RunContinuationsAsynchronously);
                engine.RecognizeCompleted+=(_,e)=>
                {
                    if (e.Cancelled || e.Error!=null || e.Result==null) done.TrySetResult(null);
                    else done.TrySetResult(new(e.Result.Text,e.Result.Confidence));
                };
                stop.Token.ThrowIfCancellationRequested();
                engine.SetInputToDefaultAudioDevice();
                using var cancel=stop.Token.Register(()=>
                {
                    try { engine.RecognizeAsyncCancel(); } catch (InvalidOperationException) { }
                    done.TrySetResult(null);
                });
                stop.Token.ThrowIfCancellationRequested();
                listening=engine;
                engine.RecognizeAsync(RecognizeMode.Single);
                var result=await done.Task.ConfigureAwait(false);
                return stop.IsCancellationRequested ? null : result;
            }
            finally { listening=null; Volatile.Write(ref busy,0); }
        },token);

    public void Finish()
    {
        try { listening?.RecognizeAsyncStop(); }
        catch (InvalidOperationException) { }
    }

    public Task ReadAsync(string text,CancellationToken token) => Task.Run(()=>
    {
        if (Interlocked.Exchange(ref busy,1)!=0) return;
        try
        {
            using var voice=new SpeechSynthesizer();
            using var registration=token.Register(voice.SpeakAsyncCancelAll);
            token.ThrowIfCancellationRequested();
            voice.Speak(text);
        }
        finally { Volatile.Write(ref busy,0); }
    },token);
}
