using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Text;

public class Program
{
    const string Marker = "\n--OMNIVOICE_LOCAL_PAYLOAD_ZIP--\n";

    public static int Main()
    {
        var exePath = Process.GetCurrentProcess().MainModule.FileName;
        var installDir = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "OmniVoiceLocal"
        );

        var tempDir = Path.Combine(Path.GetTempPath(), "OmniVoiceLocalSetup_" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(tempDir);

        try
        {
            var payloadZip = Path.Combine(tempDir, "payload.zip");
            ExtractPayload(exePath, payloadZip);
            ZipFile.ExtractToDirectory(payloadZip, tempDir);

            var script = Path.Combine(tempDir, "install.ps1");
            if (!File.Exists(script))
            {
                throw new FileNotFoundException("Installer payload is missing install.ps1", script);
            }

            var ps = Process.Start(new ProcessStartInfo
            {
                FileName = "powershell.exe",
                Arguments = "-NoProfile -ExecutionPolicy Bypass -File \"" + script + "\" -InstallDir \"" + installDir + "\"",
                WorkingDirectory = tempDir,
                UseShellExecute = true,
            });
            if (ps == null) return 1;
            ps.WaitForExit();
            return ps.ExitCode;
        }
        catch (Exception ex)
        {
            ShowMessage("Install failed: " + ex.Message);
            return 1;
        }
        finally
        {
            try { Directory.Delete(tempDir, true); } catch { }
        }
    }

    static void ExtractPayload(string exePath, string outputZip)
    {
        var bytes = File.ReadAllBytes(exePath);
        var markerBytes = Encoding.UTF8.GetBytes(Marker);
        var index = LastIndexOf(bytes, markerBytes);
        if (index < 0)
        {
            throw new InvalidOperationException("This setup file does not contain an OmniVoice payload.");
        }
        var start = index + markerBytes.Length;
        using (var output = File.Create(outputZip))
        {
            output.Write(bytes, start, bytes.Length - start);
        }
    }

    static int LastIndexOf(byte[] haystack, byte[] needle)
    {
        for (var i = haystack.Length - needle.Length; i >= 0; i--)
        {
            var found = true;
            for (var j = 0; j < needle.Length; j++)
            {
                if (haystack[i + j] != needle[j])
                {
                    found = false;
                    break;
                }
            }
            if (found) return i;
        }
        return -1;
    }

    static void ShowMessage(string message)
    {
        var process = Process.Start(new ProcessStartInfo
        {
            FileName = "powershell.exe",
            Arguments = "-NoProfile -Command \"Add-Type -AssemblyName PresentationFramework; [System.Windows.MessageBox]::Show('" + message.Replace("'", "''") + "', 'OmniVoice Local Setup')\"",
            UseShellExecute = false,
            CreateNoWindow = true,
        });
        if (process != null) process.WaitForExit();
    }
}
