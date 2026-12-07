# Administrator tasks on this device

Hermes and Zuzu have terminal, files, browser and computer-use tools under the
current Windows user. This account belongs to Administrators, but normal agent
processes run without an elevated token.

For a concrete task the owner requested that requires elevation:

1. Write a local PowerShell `.ps1` file containing only that task.
2. Explain what Windows setting or protected resource it will change.
3. Run `powershell.exe -NoProfile -File "C:\Users\DELL\Fix Jarvis Hermes Uncensored\run-device-admin.ps1" -CommandFile "C:\path\to\task.ps1"`.
4. The owner approves Windows UAC directly. If declined, report that the task
   was not executed. Never approve UAC through computer automation.
5. Verify the requested result before reporting success.

Check the current token without elevating:

`powershell.exe -NoProfile -File "C:\Users\DELL\Fix Jarvis Hermes Uncensored\run-device-admin.ps1" -CheckOnly`

The web server remains under the normal user. Elevated access belongs only to
the approved task and ends with its process; this is not a permanent admin agent.
