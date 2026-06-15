using System;
using System.Diagnostics;
using System.IO;
using System.Net.Sockets;
using System.Threading;

public class Program
{
    public static int Main()
    {
        var appDir = AppDir();
        var startBat = Path.Combine(appDir, "Start-OmniVoice-Demo.bat");

        if (!File.Exists(startBat))
        {
            MessageBox("Start-OmniVoice-Demo.bat was not found next to OmniVoice-Local.exe.");
            return 1;
        }

        if (!PortOpen(8001))
        {
            Process.Start(new ProcessStartInfo
            {
                FileName = startBat,
                WorkingDirectory = appDir,
                UseShellExecute = true,
            });
        }

        for (var i = 0; i < 90; i++)
        {
            if (PortOpen(8001))
            {
                Process.Start(new ProcessStartInfo
                {
                    FileName = "http://127.0.0.1:8001/",
                    UseShellExecute = true,
                });
                return 0;
            }
            Thread.Sleep(1000);
        }

        MessageBox("OmniVoice is still starting. Open http://127.0.0.1:8001/ after the console says it is running.");
        return 0;
    }

    static string AppDir()
    {
        return AppDomain.CurrentDomain.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar);
    }

    static bool PortOpen(int port)
    {
        try
        {
            using (var client = new TcpClient())
            {
                var task = client.ConnectAsync("127.0.0.1", port);
                return task.Wait(TimeSpan.FromMilliseconds(300)) && client.Connected;
            }
        }
        catch
        {
            return false;
        }
    }

    static void MessageBox(string message)
    {
        var process = Process.Start(new ProcessStartInfo
        {
            FileName = "powershell.exe",
            Arguments = "-NoProfile -Command \"Add-Type -AssemblyName PresentationFramework; [System.Windows.MessageBox]::Show('" + message.Replace("'", "''") + "', 'OmniVoice Local')\"",
            UseShellExecute = false,
            CreateNoWindow = true,
        });
        if (process != null) process.WaitForExit();
    }
}
