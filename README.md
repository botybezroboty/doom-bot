# Bot do Dooma z kanału Boty bez roboty

Skryptowy bot do Freedoom 2 przez ViZDoom. W drugim odcinku wyznacza trasę na podstawie pliku poziomu. Wyniki porównania na MAP01 są w [results.md](results.md).

Pierwsza wersja powstała podczas nagrywania filmu. Stan z filmu, z polskimi nazwami, jest pod tagiem `etap-8`, a tabela starych i nowych nazw w [prompts/README.md](prompts/README.md).

![Bot z filmu gra na MAP01, seed 1019](docs/bot-map01.gif)

Pierwszy film, w którym ten bot powstaje krok po kroku: https://youtu.be/BkiKcZ9qbKg. Drugi film, w którym bot przestaje chodzić trasą zapisaną w kodzie i sam układa plan z pliku poziomu: https://youtu.be/sTRgWgxjiR8. Pytania, własne boty i pomysły na kolejne: [Discord kanału Boty bez roboty](https://discord.gg/6QCNXAGntW).

## Wyniki po drugim filmie

- Bot nie ma w kodzie żadnej trasy. Przed grą czyta plik poziomu i sam układa plan do wyjścia, także po klucze i przez drzwi, przełączniki, windy i teleporty.
- W kodzie nie ma nazwy żadnego poziomu ani współrzędnych wpisanych na stałe. Część reguł powstała jednak przy przeszkodach z pięciu poziomów, na których agent pracował, na przykład wycofanie się spod drzwi przy beczkach.
- Na MAP01 trasa z pliku poziomu dała 99 wyjść na 100 nowych seedów (stała trasa z pierwszego filmu: 98) i medianę przejścia 34,9 s zamiast 51,3 s. To pomiar z kroku 3, powtórzony z tym samym wynikiem w kroku 5; po krokach 6 i 7 drabinka sprawdza MAP01 na 20 grach.
- W teście bez potworów bot dochodzi do wyjścia w 20 grach na 20 na każdym z poziomów MAP01–MAP05.
- Z potworami dochodzi do wyjścia tylko na MAP01. Na MAP02–MAP05 ginie w każdej grze, bo walka jest dalej ta z pierwszego filmu. Walka to temat następnego filmu.

Tabele są w [results.md](results.md), prompty drugiego filmu w [prompts/odcinek-2.md](prompts/odcinek-2.md).

## Wyniki bota z pierwszego filmu

- Przechodzi MAP01 w około 50 sekund czasu gry. Człowiek, z którym się ścigał, potrzebował 86,5 s.
- Na seedach, których nie widział przy poprawkach, dochodzi do wyjścia w 98-99 grach na 100.
- Na drugim poziomie (MAP02) nie dochodził do wyjścia ani razu na 20 gier. Znał na pamięć tylko pierwszy poziom.

Bot jest skryptem regułowym bez uczenia maszynowego ani modelu AI działającego w trakcie gry. Aktualne zasady są w [goal.md](goal.md).

| Seedy | Wyjścia przed ostatnią poprawką | Wyjścia po niej |
|---|---:|---:|
| 80 znanych agentowi | 71 | 80 |
| 100 odłożonych przez agenta przed poprawką | 87 | 99 |
| 100 niezależnych (sprawdzenie poza nagraniem) | 86 | 98 |

Wszystkie pomiary agenta są w [results.md](results.md).

## Uruchomienie krok po kroku

Sprawdzone na Windows 11 z Pythonem 3.12.10. Na innych systemach nikt tego jeszcze nie próbował. Niczego nie trzeba kupować: biblioteka ViZDoom ma w paczce darmowego Freedooma. Całość zajmuje kilka minut.

### 1. Otwórz PowerShell

Kliknij Start, wpisz `PowerShell` i naciśnij Enter. Wszystkie polecenia poniżej wklejasz do tego okna, po jednym, i zatwierdzasz Enterem.

### 2. Zainstaluj Gita i Pythona 3.12

Jeśli już je masz, pomiń ten krok.

```powershell
winget install -e --id Git.Git
winget install -e --id Python.Python.3.12
```

Windows może zapytać o zgodę na instalację. Po instalacji zamknij PowerShell i otwórz go od nowa, żeby zobaczył nowe programy. Sprawdź, czy działają:

```powershell
git --version
py -3.12 --version
```

Oba polecenia powinny wypisać numer wersji.

### 3. Pobierz projekt

Projekt musi leżeć w folderze o krótkiej ścieżce bez spacji, na przykład `C:\doom-bot`. Przy długiej ścieżce albo spacji w nazwie ViZDoom 1.3.2 na Windowsie gubi powtórki albo się zawiesza.

```powershell
git clone https://github.com/botybezroboty/doom-bot.git C:\doom-bot
cd C:\doom-bot
```

### 4. Zainstaluj paczki

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Pierwsze polecenie tworzy w folderze projektu osobne środowisko Pythona (`.venv`), żeby nic nie mieszało się z resztą komputera. Drugie pobiera do niego ViZDoom i dwie pomocnicze paczki. Trwa to kilkanaście sekund.

### 5. Uruchom jedną grę

```powershell
.\.venv\Scripts\python.exe bot.py 1002
```

Gra działa bez okna i trwa kilka sekund. Na końcu zobaczysz linię podobną do tej.

```
1002 exit 1257 map01_planner_1002_20261121_151600_467877
```

Po kolei: seed, czyli numer gry, od którego zależy zachowanie potworów, potem wynik (`exit` to wyjście z poziomu, `death` to zgon, `timeout` to koniec czasu), liczba tików gry (35 tików to sekunda) i nazwa plików tej gry.

### 6. Obejrzyj, co bot zrobił

```powershell
explorer replays
```

W folderze `replays` każda gra obecnego bota ma cztery pliki.

- `.mp4`: film z gry, otwórz go dwuklikiem,
- `.lmp`: powtórka, z której gra odtworzy całe przejście,
- `.jsonl`: dziennik z planem początkowym, pozycją bota, akcjami i życiem w kolejnych tikach,
- `.png`: plan początkowy w kolorze żółtym i faktyczna droga bota w kolorze niebieskim.

Możesz podać kilka seedów naraz, na przykład `bot.py 1 5 1002`. Część numerów bot odrzuca, bo na Windowsie biblioteka obcina zbyt duże numery i różne seedy dawałyby tę samą grę. Wtedy po prostu podaj inny numer.

### Następnym razem

Wystarczy otworzyć PowerShell i wpisać:

```powershell
cd C:\doom-bot
.\.venv\Scripts\python.exe bot.py 1002
```

## Mapy poziomów i trasy bota

`draw_level.py` zapisuje PNG na podstawie wybranego poziomu z dołączonego Freedooma 2. Korzysta z Pygame w `.venv` i przy samym rysowaniu nie uruchamia gry.

```powershell
.\.venv\Scripts\python.exe draw_level.py MAP01 --output docs\map01.png
.\.venv\Scripts\python.exe draw_level.py MAP02 --output docs\map02.png
.\.venv\Scripts\python.exe draw_level.py MAP02 --action-plan --output docs\map02-action-plan.png
.\.venv\Scripts\python.exe draw_level.py MAP01 --seed-list seeds_reliability_heldout.json --output docs\map01-routes.png
```

Opcja `--action-plan` pokazuje kolejność działań przed startem. Opcja `--seed-list` odtwarza zbiorczą mapę z 100 dzienników i powtórek wersji z commita `19b387b`, jeśli są w `replays/`. Niebieskie linie pokazują rzeczywiste pozycje z dzienników. Kropki oznaczają spadki życia między kolejnymi odczytami. Przy końcu gry znacznik trafia na ostatnią zapisaną pozycję.

## Sprawdzenie wszystkiego jednym poleceniem

```powershell
.\.venv\Scripts\python.exe run_suite.py
```

Polecenie sprawdza MAP01–MAP05 po 20 razy z potworami i bez nich na wspólnych seedach. Wypisuje tabelę, a w nowym katalogu `replays/suite_*/` zapisuje szczegółowe CSV, listę seedów i po jednym PNG na poziom. Obok tras i ubytków życia obraz zaznacza koniec gry po zgonie lub limicie czasu. Zastój to co najmniej 35 prób ruchu w oknie 105 tików, podczas którego bot oddalił się o najwyżej 24 jednostki od początku okna. Jeśli gra nie startuje, obraz pokazuje obszar dostępny w początkowej geometrii, dalsze obszary rozpatrzone podczas planowania i bariery na granicy. Zasady limitów są w [goal.md](goal.md).

Tabela i CSV podają czas przygotowania jednego planu w sekundach dla każdego poziomu. Obie serie używają tego samego planu.

Dotychczasowe sprawdzenie MAP01 z testami celowania jest dostępne osobno.

```powershell
.\.venv\Scripts\python.exe check_all.py
```

Trwa około trzech i pół minuty. Uruchamia testy celowania, 20 par gier na arenie `defend_the_center` (bot celujący przeciw losowemu) i 20 gier na MAP01 na nowych seedach. Na końcu podaje liczbę wyjść, zgonów i medianę czasu, a najlepszą grę zapisuje jako film. Uwaga: polecenie nadpisuje pliki `proof_center.csv` i `proof_map01.csv`.

## Zagraj sam

```powershell
.\.venv\Scripts\python.exe play_manually.py
```

Otwiera okno, w którym przechodzisz MAP01 na klawiaturze i myszy, a program mierzy czas do naciśnięcia przełącznika wyjścia. Dwa przejścia z filmu leżą w folderze [human-runs](human-runs).

## Zmień coś w bocie

`navigation.py` wyznacza przejścia z geometrii WAD-a. Jeżeli do wyjścia trzeba najpierw zmienić stan mapy, `progression.py` szuka kolejności podniesienia kluczy, otwierania drzwi i uruchamiania przełączników, wind oraz teleportów. Przełączniki łączy z sektorami za pomocą tagów zapisanych w WAD-zie. `bot.py` wykonuje plan i korzysta z własnej wysokości, żeby rozpoznać dojazd windy do poziomu wyjścia. [Akcje linii w kodzie Doom](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/p_spec.c) · [Przełączniki w kodzie Doom](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/p_switch.c)

Planer uwzględnia zjazd windą, jednorazowe zamykanie drzwi, stałe dekoracje blokujące przejście i wąskie szczeliny, które gracz może pokonać rozpędem. [Windy w kodzie Doom](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/p_plats.c) · [Wymiary obiektów](https://github.com/id-Software/DOOM/blob/master/linuxdoom-1.10/info.c)

Porównanie wersji z filmu i planera na zapisanej liście seedów MAP01 można odtworzyć poniższymi poleceniami. Każde wymaga nowej nazwy docelowego CSV.

```powershell
.\.venv\Scripts\python.exe compare_planner.py run baseline seeds_planner.json replays\planner_baseline_repeat.csv
.\.venv\Scripts\python.exe compare_planner.py run planner seeds_planner.json replays\planner_new_repeat.csv
.\.venv\Scripts\python.exe compare_planner.py run planner seeds_map02_actions.json replays\planner_map02_repeat.csv --map MAP02 --both-modes
```

W normalnej grze potwory są włączone. `--no-monsters` służy do osobnego testu nawigacji. Próby bez potworów nie wchodzą do wyniku przejść.

Po zmianie puść bota na kilku seedach i porównaj wyniki ze starą wersją na tych samych seedach. Jedna gra nic nie mówi, bo potwory za każdym razem zachowują się inaczej.

## Praca z agentem AI

Bot powstał w aplikacji Codex, ale możesz użyć dowolnego agenta, który pracuje na plikach w folderze. Otwórz w nim folder projektu i pisz, co widzisz i czego chcesz. Zasady, których agent ma się trzymać, są w `AGENTS.md`. Prompty z filmów, po kolei i z wynikiem każdego, leżą w [prompts/README.md](prompts/README.md) (pierwszy film) i w [prompts/odcinek-2.md](prompts/odcinek-2.md) (drugi).

Dwie rady z filmu: każ agentowi pytać o zgodę, zanim zrobi coś poza folderem projektu, i nie wierz samemu raportowi. Obejrzyj film z gry.

## Jak się w tym odnaleźć

| Plik | Co to jest |
|---|---|
| `bot.py` | sterowanie botem, walka i zapis rozgrywki |
| `navigation.py` | planowanie trasy z geometrii poziomu |
| `progression.py` | kolejność kluczy, drzwi, przełączników, wind i teleportów, ułożona z pliku poziomu |
| `draw_level.py` | obrazek poziomu z jego pliku, z planem albo z drogami bota |
| `run_suite.py`, `suite_map.py` | drabinka: po 20 gier na MAP01–MAP05 z potworami i bez, tabela i zbiorcze obrazki |
| `defend_the_center.py` | pierwszy bot, na prostej arenie, i bot losowy do porównania |
| `check_all.py` | jedno polecenie, które sprawdza oba |
| `play_manually.py` | tryb, w którym grasz sam |
| `goal.md` | cel i zasady pojedynku |
| `results.md` | wszystkie wyniki i diagnozy zapisane przez agenta |
| `AGENTS.md` | zasady projektu dla agenta AI |
| `AGENT-NOTES.md` | opis projektu napisany przez agenta w trakcie pracy |
| `prompts/` | wszystkie prompty z obu filmów, po kolei, z wynikiem każdego |
| `human-runs/` | dwie powtórki ręcznych przejść |
| `comparison_*.csv`, `reliability_*.csv`, `seeds_*.json` | tabele i listy seedów z kolejnych porównań |

Skrypty `compare_demons.py`, `compare_ammo.py`, `compare_three.py`, `compare_shotgun_final.py`, `diagnose_deaths.py` i część `compare_reliability.py` czytają powtórki z nagrań do filmu. Tych plików nie ma w repozytorium, bo zajmują kilka gigabajtów, więc te skrypty zgłoszą brak pliku. `trial_map02.py` celowo odmawia działania, gdy `bot.py` został zmieniony.

## Historia krok po kroku

Historia commitów jest prawdziwa: 56 commitów agenta, w kolejności i z godzinami z nagrań. Stan projektu po każdym kroku ma swój tag, więc możesz cofnąć się do dowolnego miejsca filmu:

```powershell
git checkout etap-6     # bot, który biegnie do wyjścia i ani razu nie strzela
git checkout krok-7c    # bot przed poprawką z beczkami
git checkout master     # stan końcowy
```

Tagi pierwszego filmu po kolei: `etap-1`, `etap-2`, `etap-3`, `krok-3b`, `krok-3d`, `etap-4`, `krok-4b`, `etap-5`, `krok-4c`, `krok-4d`, `etap-6`, `krok-6b`, `krok-6c`, `etap-7`, `krok-7b`, `krok-7c`, `krok-7d`, `etap-8`. Który prompt doprowadził do którego tagu, jest w [prompts/README.md](prompts/README.md). Pod tagami pliki mają polskie nazwy z filmu; angielskie są od zmiany po filmie.

Drugi film to 10 commitów agenta z jednego dnia nagrań. Na ekranie kroki mają numery od 1 do 8, a stan po każdym z nich ma tag od `odc2-krok-1` do `odc2-krok-8`:

```powershell
git checkout odc2-krok-2    # obrazki poziomów, bot jeszcze ze stałą trasą
git checkout odc2-krok-5    # plan z kluczami, drzwiami i windami na MAP02
```

Prompt i wynik każdego kroku są w [prompts/odcinek-2.md](prompts/odcinek-2.md).

## Zadania dla Was

1. Walka. Na MAP02–MAP05 bot zna drogę do wyjścia, ale z potworami ginie w każdej grze. Na MAP01 w porównaniu na 100 seedach przegrał jedną grę. Walka to temat następnego filmu, więc jeśli poprawicie ją wcześniej niż ja, pokażcie to na Discordzie.
2. Własny pomysł: inny poziom, inna gra, inne zasady.

Poprawki są mile widziane. Zrób fork, wprowadź zmianę i wyślij pull request. Jak zmierzyć zmianę i co wpisać w pull requeście, jest w [CONTRIBUTING.md](CONTRIBUTING.md). Trzy prośby:

- trzymaj się zasad z `goal.md` albo napisz wprost, którą zmieniasz i dlaczego,
- podaj wynik na seedach, na których niczego nie stroiłeś, obok wyniku obecnej wersji na tych samych seedach,
- jedna zmiana na jeden pull request.

Własnego bota, także do innej gry, pokaż na [Discordzie](https://discord.gg/6QCNXAGntW) w kanale `wasze-boty`.

## Gdy coś nie działa

- `py` albo `git` „nie jest rozpoznawany jako nazwa polecenia”: zamknij PowerShell i otwórz go od nowa po instalacji. Jeśli to nie pomoże, zainstaluj program jeszcze raz (krok 2).
- Gra się zawiesza albo w folderze `replays` nie ma powtórki: projekt leży w długiej ścieżce albo w ścieżce ze spacją. Przenieś go na przykład do `C:\doom-bot`. Autorzy ViZDoom przygotowali już poprawki tego błędu, wejdą do kolejnej wersji biblioteki.
- Bot odrzuca seed z komunikatem o obcięciu seeda silnika: podaj inny numer.
- Polskie znaki w oknie PowerShella są rozsypane: wpisz `$env:PYTHONUTF8 = "1"` przed uruchomieniem.
- Przy starcie silnika gry na moment pojawia się jego okno. Skrypty uruchamiają silnik na osobnym, niewidocznym pulpicie, żeby go nie było widać, więc nie powinno się to zdarzać.

Jeśli nic z tej listy nie pomaga, napisz na [Discordzie](https://discord.gg/6QCNXAGntW) w kanale `pomoc`. Podaj system, wersję Pythona, wpisane polecenie i cały komunikat błędu jako tekst.

## Licencja

Kod z tego repozytorium jest na licencji MIT, patrz [LICENSE](LICENSE). ViZDoom i Freedoom nie są częścią repozytorium, instaluje je `pip`. ViZDoom ma licencję MIT, a silnik ZDoom, na którym stoi, ma własne licencje. Freedoom jest na licencji BSD.

## ViZDoom

Bot działa dzięki bibliotece [ViZDoom](https://github.com/Farama-Foundation/ViZDoom), która powstała na Politechnice Poznańskiej. Jeśli Ci się przyda, zostaw jej gwiazdkę. Autorzy proszą o cytowanie tych prac:

- M. Wydmuch, M. Kempka, W. Jaśkowski, „ViZDoom Competitions: Playing Doom from Pixels”, IEEE Transactions on Games, 2019, [arXiv:1809.03470](https://arxiv.org/abs/1809.03470)
- M. Kempka, M. Wydmuch, G. Runc, J. Toczek, W. Jaśkowski, „ViZDoom: A Doom-based AI Research Platform for Visual Reinforcement Learning”, IEEE CIG 2016, [arXiv:1605.02097](https://arxiv.org/abs/1605.02097)
