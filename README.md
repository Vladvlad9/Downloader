# Downloader

Первый рабочий этап: десктопное приложение на Python и PySide6 для скачивания
одного видео по ссылке YouTube или TikTok либо клипа Twitch. Есть выбор папки и качества,
прогресс, отмена и журнал ошибок. Видео и звук объединяет FFmpeg.
В разделе SoundCloud можно скачать отдельный трек как MP3 по ссылке на его страницу.
Во вкладке «Фото Instagram» можно сохранить отдельное фото или фото из карусели по ссылке на публикацию.
Снимки каждого поста сохраняются в отдельной подпапке `instagram-<код поста>`.
Вставь ссылку в поле ввода. Приложение откроет подходящий раздел и запустит предпросмотр.

## Запуск на macOS

Нужен Python 3.11 или новее. Из папки проекта:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

FFmpeg и Deno устанавливаются отдельно. Если пользуешься Homebrew:

```bash
brew install ffmpeg deno
```

Если уже установлен Node.js 22+, приложение использует его при отсутствии Deno.

## Запуск на Windows

Из PowerShell в папке проекта:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

Установи [FFmpeg](https://ffmpeg.org/download.html) и
[Deno](https://docs.deno.com/runtime/getting_started/installation/), добавь папки
с исполняемыми файлами в `PATH` и перезапусти терминал/PyCharm.
Проверка: `ffmpeg -version`, `ffprobe -version`, `deno --version`.
Без FFmpeg приложение выбирает только форматы, в которых видео и звук уже вместе;
такой формат бывает доступен не для любого ролика или качества.

## PyCharm

Выбери интерпретатор существующего виртуального окружения:

- macOS: `.venv/bin/python`;
- Windows: `.venv\Scripts\python.exe`.

Запускай `main.py`. В процессе `--worker` открывается загрузчик, а не второе окно.

## Как устроен код

- `main.py` — точка входа приложения и фонового процесса.
- `downloader/window.py` — окно и действия пользователя.
- `downloader/download.py` — проверка ссылок и параметры yt-dlp.
- `downloader/controller.py` — QProcess, прогресс и остановка дерева процессов.
- `tests/` — проверки ссылок, процесса и взаимодействия с загрузчиком.

Загрузка выполняется вне GUI. Аргументы передаются без shell. Настройки и плагины
пользовательской установки yt-dlp не подхватываются. При отмене останавливаются
также дочерние FFmpeg/JavaScript-процессы; временные `.part`-файлы могут остаться
для повторного запуска. Существующие готовые видео не перезаписываются.

Качество «до 1080p» — верхний предел, а не обещание наличия такого разрешения.
Расширение выбирает yt-dlp: результат может быть MP4, WebM или MKV.
На отдельных дорожках прогресс начинается заново; 100% означает готовый файл.

## Доступ к публикациям

Вставляй ссылку на отдельную публичную публикацию. Профили, плейлисты,
прямые эфиры и вход через браузерную сессию не поддерживаются.
Доступ зависит от сайта, региона, авторизации и текущей версии yt-dlp.
Проверить версию и обновить загрузчик можно через «Настройки» → «Обновление…».
Если приложение запускается из виртуального окружения, можно также выполнить команду:

```bash
python -m pip install -U "yt-dlp[default,curl-cffi]"
```

Минимальная версия ОС зависит от установленной версии PySide6/Qt.

## Проверки

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
```

В PowerShell сначала выполни `$env:QT_QPA_PLATFORM = "offscreen"`, затем
`.\.venv\Scripts\python.exe -m unittest discover -s tests -v`.
После проверок удали переменную командой `Remove-Item Env:QT_QPA_PLATFORM`,
чтобы обычный запуск снова показывал окно.

Документация: [PySide6](https://doc.qt.io/qtforpython-6/),
[yt-dlp](https://github.com/yt-dlp/yt-dlp),
[JavaScript для YouTube](https://github.com/yt-dlp/yt-dlp/wiki/EJS).

## Готовые сборки

На **Mac с Apple Silicon** из папки проекта:

```bash
.venv/bin/python -m pip install -r requirements-build.txt
.venv/bin/python packaging/build.py
```

На **Windows x64** из PowerShell с 64-битным Python:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe packaging\build.py
```

Скрипт собирает приложение с Python, FFmpeg, ffprobe и Deno, проверяет запуск окна
и преобразование локального тестового файла в MP3. ZIP появится в папке `dist`.
Извлеки архив целиком и открой `Downloader.app` или `Downloader/Downloader.exe`.
Для этих сборок yt-dlp обновляется вместе с приложением.

Когда файлы проекта попадут в репозиторий, в **GitHub Actions → Build Downloader**
можно запустить сборку обеих платформ вручную. ZIP-файлы появятся в артефактах
запуска. Для публичного распространения нужно отдельно настроить подпись, а для
macOS также нотариальное заверение Apple.
