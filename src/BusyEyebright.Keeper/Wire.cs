using System.IO;
using System.Buffers.Binary;
using System.IO.Pipes;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace BusyEyebright.Keeping;

/// <summary>
/// What a window and a keeper say to each other over a pipe. A keeper outlives updates of the program, so a new window must understand an old keeper:
/// fields and kinds are only added, none changes its meaning.
/// </summary>
/// <param name="Do">list; open – starts a program or joins the one with this key; join – only joins; forget – an ended one is not needed any more.</param>
internal sealed record Ask(string Do, string? Key = null, string? Line = null, string? Folder = null, Dictionary<string, string>? Environment = null, int Cols = 80, int Rows = 24);

/// <param name="Code">How the program has ended; null while it works.</param>
internal sealed record Kept(string Key, int? Code);

/// <param name="Problem">Why it could not be done, in the words of Windows.</param>
internal sealed record Answer(int Version, Kept[] All, string? Problem = null);

[JsonSerializable(typeof(Ask)), JsonSerializable(typeof(Answer))]
internal sealed partial class Words : JsonSerializerContext;

/// <summary>Four bytes of length, one of the kind, the body.</summary>
internal static class Wire
{
    /// <summary>Sized comes from a keeper too: what follows was drawn for this size. Live: the past is over, from here on the program itself speaks.</summary>
    internal const byte Ask = (byte)'J', Said = (byte)'O', Typed = (byte)'T', Sized = (byte)'S', Ended = (byte)'E', End = (byte)'X', Live = (byte)'L';
    internal const int Longest = 4 << 20;

    internal static async Task Send(Stream pipe, byte kind, ReadOnlyMemory<byte> body, CancellationToken stop = default)
    {
        var all = new byte[5 + body.Length]; // At once: two halves of different messages must not mix.
        BinaryPrimitives.WriteInt32LittleEndian(all, body.Length);
        all[4] = kind;
        body.CopyTo(all.AsMemory(5));
        await pipe.WriteAsync(all, stop);
    }

    /// <returns>Null when the other side has gone, or speaks something else.</returns>
    internal static async Task<(byte Kind, byte[] Body)?> Hear(Stream pipe, CancellationToken stop = default)
    {
        try
        {
            var head = new byte[5];
            await pipe.ReadExactlyAsync(head, stop);
            if (BinaryPrimitives.ReadInt32LittleEndian(head) is < 0 or > Longest) return null;
            var body = new byte[BinaryPrimitives.ReadInt32LittleEndian(head)];
            await pipe.ReadExactlyAsync(body, stop);
            return (head[4], body);
        }
        catch (Exception error) when (error is IOException or ObjectDisposedException or OperationCanceledException) { return null; }
    }

    internal static byte[] Number(int value)
    {
        var body = new byte[4];
        BinaryPrimitives.WriteInt32LittleEndian(body, value);
        return body;
    }

    internal static (int Cols, int Rows) Size(byte[] body) => BinaryPrimitives.ReadInt32LittleEndian(body) is var size ? (size & 0xffff, size >> 16) : default;

    internal static byte[] Size(int cols, int rows) => Number(rows << 16 | cols & 0xffff);

    internal static T? Parse<T>(byte[] body, System.Text.Json.Serialization.Metadata.JsonTypeInfo<T> kind) where T : class
    {
        try { return JsonSerializer.Deserialize(body, kind); }
        catch (JsonException) { return null; }
    }
}
