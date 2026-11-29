Output web/demo.gif

Set Shell "zsh"
Set FontSize 14
Set Width 1140
Set Height 820
Set Padding 22
Set TypingSpeed 35ms
Set Theme {"name": "skimp-zinc", "black": "#09090b", "red": "#f87171", "green": "#34d399", "yellow": "#fbbf24", "blue": "#60a5fa", "magenta": "#c084fc", "cyan": "#38bdf8", "white": "#fafafa", "brightBlack": "#71717a", "brightRed": "#fca5a5", "brightGreen": "#6ee7b7", "brightYellow": "#fde68a", "brightBlue": "#93c5fd", "brightMagenta": "#d8b4fe", "brightCyan": "#67e8f9", "brightWhite": "#ffffff", "background": "#0c0c0e", "foreground": "#fafafa", "selection": "#27272a", "cursor": "#fafafa"}

Hide
Type 'export PATH="$PWD/.venv/bin:$PATH" && cd "$(mktemp -d)" && export PS1="$ " && clear'
Enter
Sleep 500ms
Show

Type "skimp generate-sample --out sample_trace.json"
Sleep 300ms
Enter
Sleep 2s

Type "skimp analyze sample_trace.json --daily-runs 1000 --html report.html"
Sleep 300ms
Enter
Sleep 5s
