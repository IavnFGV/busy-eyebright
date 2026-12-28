# Чужие библиотеки

В установщике лежит .NET 10 Desktop Runtime от Microsoft, лицензия MIT, без изменений. Текст лицензии и список входящих в него частей: [dotnet/runtime](https://github.com/dotnet/runtime/blob/main/LICENSE.TXT), [dotnet/wpf](https://github.com/dotnet/wpf/blob/main/LICENSE.TXT), [THIRD-PARTY-NOTICES](https://github.com/dotnet/runtime/blob/main/THIRD-PARTY-NOTICES.TXT).

Там же лежит [Python](https://www.python.org/) 3.14, официальная сборка для встраивания, без изменений. Лицензия PSF License Agreement, вместе с лицензиями входящих в Python библиотек она лежит рядом с программой: `app/licenses/Python-LICENSE.txt`.

Страницу доски показывает [Microsoft Edge WebView2](https://developer.microsoft.com/microsoft-edge/webview2/): в установщике лежит его библиотека, сам WebView2 уже есть в Windows. Лицензия Microsoft лежит рядом с программой: `app/licenses/WebView2-LICENSE.txt`.

Шрифт [Onest](https://github.com/googlefonts/onest) и сделанный из него шрифт названий Busy Garden Petal из [Делового сада](https://github.com/IavnFGV/busy-garden), лицензия у обоих SIL Open Font License 1.1. Её текст лежит рядом с программой: `app/licenses/Onest-OFL.txt` и `app/service/board/OFL.txt`.

Контуры логотипов OpenAI и Claude взяты из набора [Simple Icons](https://simpleicons.org), лицензия CC0. Контур знака Antigravity взят со [страницы для прессы](https://antigravity.google/press/). Сами знаки принадлежат OpenAI, Anthropic и Google и стоят здесь только для того, чтобы было видно, о чьём лимите речь. Очанка с этими компаниями не связана.

Запуск чатов в фоне сделан по примеру [Mizar](https://github.com/Przemotar/mizar) и [CodeShellManager](https://github.com/umage-ai/CodeShellManager), лицензия у обоих MIT. Взяты подходы и список известных ловушек, кода из них здесь нет.

Терминал чата рисует [xterm.js](https://github.com/xtermjs/xterm.js) 6.0.0 с дополнениями fit и unicode11, лицензия MIT, без изменений. Её текст стоит в начале файлов `app/service/board/xterm.js` и `xterm.css`.

Подход к работе с терминалом взят из [VS Code](https://github.com/microsoft/vscode) и его библиотеки [node-pty](https://github.com/microsoft/node-pty), лицензия у обоих MIT: отдельный хранитель терминалов, повтор прошлого при новом подключении, ожидание медленной страницы и обход ловушек консоли Windows. Кода из них здесь нет, подробнее – в `docs/terminal.md`.

Установщик собран программой [Inno Setup](https://jrsoftware.org/isinfo.php).
