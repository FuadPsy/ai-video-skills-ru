# Скилы для AI-видео на русском

12 скилов для Claude: от идеи ролика до приёмки готового клипа. Собраны на реальных роликах, сделанных в Google Flow (Omni, Veo, Nano Banana), HeyGen, ElevenLabs и Remotion.

**In English:** 12 Claude skills, written in Russian, for directing, prompting, voicing and quality-checking AI-generated video. Includes four small scripts for camera previz, take review, colour matching and voice assembly.

## Что внутри

| Скил | Что делает |
|---|---|
| [motion-director](skills/motion-director) | Выбирает мир ролика и не пускает шаблонную графику |
| [realistic-ai-video](skills/realistic-ai-video) | Раскадровка и промпты в киностиле, чтобы вещи и люди не менялись между кадрами |
| [previz-kamery](skills/previz-kamery) | Черновик камеры из серых кубиков как видео-референс для генератора |
| [igra-litsa](skills/igra-litsa) | Актёрская задача для аватара: взгляд, пауза, один жест |
| [rezhissura-golosa](skills/rezhissura-golosa) | Партитура для ElevenLabs v4, замер дублей, сборка с точными паузами |
| [priemka-dublya](skills/priemka-dublya) | Проверка сырого клипа до монтажа: берём, режем, переделать |
| [odin-svet](skills/odin-svet) | Сводит цвет клипов к эталонному кадру |
| [animation-on-twos](skills/animation-on-twos) | Движение «на двойках» в AI-мультиках |
| [talking-head-rakursy](skills/talking-head-rakursy) | 14 ракурсов говорящей головы и ритм склеек |
| [razbor-video](skills/razbor-video) | Разбор чужого ролика по кадрам через rea-video |
| [stili-opuscar](skills/stili-opuscar) | Как переносить стили Lemo-Opuscar в Remotion |
| [psychology-before-sleep](skills/psychology-before-sleep) | Длинные спокойные лекции для засыпания: промпты, фактчек, визуал |

## Как поставить

**Claude Code:** скопировать нужные папки из `skills/` в `~/.claude/skills/`.

**Приложение Claude:** заархивировать папку одного скила в zip и загрузить в настройках, в разделе скилов.

Скилы ссылаются друг на друга, но работают и по одному. Скриптам нужны Python 3 и ffmpeg, части из них ещё numpy, Pillow или opencv.

В текстах есть личные привычки автора: рендер только на Remotion Lambda, никаких звуковых эффектов, ответы в чат. Меняйте под себя.

## Чужое

Часть приёмов взята из открытых проектов, авторы названы в конце каждого скила. Библиотеки `rea-video` и `lemo-opuscar` сюда не входят: скилы скачивают их у авторов, и у них свои лицензии.

Условия Google Flow, HeyGen и ElevenLabs меняются. Даты сверки указаны в тексте.

## Лицензия

[MIT](LICENSE)
