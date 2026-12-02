# Prompty z drugiego filmu, po kolei

Drugi film: bot przestaje chodzić trasą zapisaną w kodzie i sam wyznacza ją z pliku poziomu. Każdy prompt jest tu w takim brzmieniu, w jakim poszedł do agenta (aplikacja Codex, model GPT-6.2 Sol na planie Plus, tryb „Poproś o zatwierdzenie”, rozumowanie „Średni”, przez cały film ten sam czat). Pisane są jak od laika: mówią, co widać i czego chcę, a nie jak to naprawić. Przy każdym jest długość nagrania, wynik i tag, pod którym w tym repozytorium leży stan projektu po tym kroku (`git checkout <tag>`). Numery kroków są takie jak na ekranie filmu.

Prompty z pierwszego filmu są w [README.md](README.md).

## Krok 1. Nowy cel

- Nagranie: 3 min 19 s
- Wynik: nowy cel i zasady w `goal.md` oraz lista tego, co w bocie je łamie, z kolejnością zmian; kod bota bez zmian. Agent przeczytał zasady ostrzej, niż były pomyślane, i zabronił etykiet oraz liczb z paska na dole ekranu, co poprawia krok 2.
- Tag: `odc2-krok-1`

> To dalszy ciąg projektu z tego folderu. Najpierw przeczytaj AGENTS.md, pliki i historię commitów. Pracuj na nowym branchu episode-2: master zostaje bez zmian, a na GitHuba niczego nie wysyłaj.
>
> Bot przechodzi MAP01, ale zna go na pamięć: trasę ma wpisaną punkt po punkcie i na MAP02 nie doszedł do wyjścia ani razu. Zmieniam cel. Ten sam kod ma przechodzić kolejne poziomy Freedoom 2, bez żadnego punktu ani reguły wpisanej pod konkretny poziom. Przed grą bot może przeczytać cały plik poziomu, jak gracz, który zna go na pamięć: ściany, drzwi, klucze, windy, przełączniki i miejsca, w których potwory stoją na starcie. W trakcie gry dalej korzysta tylko z ekranu oraz własnej pozycji i kierunku. Pracujemy na poziomach od MAP01 do MAP05. Pozostałych nie otwieraj i nie uruchamiaj: na nich sprawdzę na końcu, czy bot nauczył się grać, czy tylko tych pięciu poziomów.
>
> Zapisz to w goal.md. Potem powiedz mi, co w obecnym bocie łamie nowe zasady i w jakiej kolejności byś to zmieniał. Kodu bota jeszcze nie ruszaj.

## Krok 2. Pokaż mi mapę

- Nagranie: 6 min 44 s
- Wynik: poprawione zasady w `goal.md` (etykiety i liczby z paska na dole są dozwolone) i polecenie `draw_level.py`, które rysuje poziom z jego pliku: [MAP01](../docs/map01.png), [MAP02](../docs/map02.png) i [drogi bota ze 100 gier na MAP01](../docs/map01-routes.png)
- Tag: `odc2-krok-2`

> Jedna poprawka do celu, bo przeczytałeś moje zdanie ostrzej, niż chciałem. Tak jak w pierwszym odcinku bot może dostawać od gry podpisy (etykiety) tego, co naprawdę widać na ekranie (potwór, beczka, broń na podłodze), oraz liczby, które pokazuje pasek na dole: życie, pancerz, amunicję i wybraną broń. Gracz też to widzi. Zabronione zostaje wszystko, czego na ekranie nie ma. Popraw to w goal.md i nie planuj rozpoznawania obrazu.
>
> Zanim zmienisz bota, chcę widzieć to, co on wie o poziomie. Zrób polecenie, które rysuje obrazek poziomu z jego pliku: ściany, drzwi, innym kolorem drzwi na klucz, klucze, windy, przełączniki, start i wyjście. Narysuj MAP01 i MAP02. Na drugim obrazku MAP01 pokaż drogi obecnego bota ze 100 gier i miejsca, w których tracił życie.

## Krok 3. Trasa z mapy

- Nagranie: 10 min 42 s
- Wynik: trasa wyznaczana z geometrii poziomu (`navigation.py`), bez punktów wpisanych w kod. Na 100 nowych seedach MAP01: stała trasa 98 wyjść, trasa z mapy 99, mediana przejścia 34,9 s zamiast 51,3 s; [najgorsza gra nowej wersji](../docs/map01-planner-worst.png)
- Tag: `odc2-krok-3`

> Teraz bot ma sam wyznaczać trasę z tej mapy, od startu do wyjścia. Usuń z niego wpisane punkty i wszystko, co jest przypięte do konkretnych miejsc na MAP01. Po każdej grze zapisuj obrazek: zaplanowana trasa i faktyczna droga bota. Porównaj starą i nową wersję na MAP01 na 100 seedach, których jeszcze nie używałeś, i pokaż mi obie liczby oraz obrazek najgorszej gry nowej wersji.

## Krok 4. Drugi poziom

- Nagranie: 3 min 45 s
- Wynik: na MAP02 planer nie znalazł trasy w żadnej z 20 prób, więc żadna gra nie ruszyła; [obrazek zasięgu](../docs/map02-planner-blocked.png) pokazuje, że bot zna tylko część poziomu i staje przed drzwiami na żółty klucz
- Tag: `odc2-krok-4`

> Puść tego samego bota na MAP02, 20 gier na różnych seedach, niczego nie poprawiaj. Chcę wiedzieć osobno, czy bot umie dojść do wyjścia, i osobno, czy po drodze przeżywa: do sprawdzenia samej trasy możesz wyłączyć potwory, ale to jest tylko test, wynik liczymy zawsze z potworami. Pokaż mi obrazek z planem i drogą i powiedz, gdzie bot kończy. Jeśli bot w ogóle nie wyznaczy trasy, pokaż na obrazku, dokąd umie dojść i co go zatrzymuje.

## Krok 5. Klucze, drzwi, przełączniki, windy

- Nagranie: 27 min 20 s
- Wynik: z pliku poziomu bot układa kolejność kluczy, drzwi, przełączników, wind i teleportów (`progression.py`); na MAP02 [plan z 21 krokami](../docs/map02-action-plan.png). MAP02 bez potworów: 20 wyjść na 20; z potworami: 20 zgonów na 20. MAP01 bez zmian, 99 na 100.
- Tag: `odc2-krok-5`

> Na obrazku widać, że bot zna tylko część poziomu i staje przed żółtymi drzwiami, a do kluczy w ogóle nie umie dojść. Gracz poszedłby najpierw po klucze. Naucz bota tego samego, dla każdego poziomu, nie tylko MAP02: z pliku poziomu ma sam ułożyć kolejność, czyli po który klucz iść i które drzwi, przełączniki i windy uruchomić po drodze, a dopiero potem iść do wyjścia. Niczego nie wpisuj pod konkretny poziom. Pokaż mi ten plan na obrazku MAP02 z ponumerowanymi krokami. Potem puść 20 gier na MAP02, osobno z potworami i osobno w teście bez potworów, oraz MAP01 na tych samych 100 seedach co ostatnio, żeby było widać, czy nic się nie zepsuło.

## Krok 6. Drabinka

- Nagranie: 14 min 45 s
- Wynik: jedno polecenie, `run_suite.py`, puszcza po 20 gier na MAP01–MAP05 z potworami i bez nich, wypisuje tabelę i rysuje po jednym zbiorczym obrazku na poziom. MAP01: 20 wyjść w obu trybach; MAP02: bez potworów 20 wyjść, z potworami 20 zgonów; na MAP03 i MAP04 bot nie umie ułożyć planu, na MAP05 kończy mu się limit planowania.
- Tag: `odc2-krok-6`

> Zrób jedno polecenie, które puszcza bota na poziomach od MAP01 do MAP05, po 20 gier na każdym, i wypisuje tabelę: poziom, wyjścia, zgony, limity czasu, a obok to samo w teście bez potworów. Do każdego poziomu jeden zbiorczy obrazek: drogi ze wszystkich gier, miejsca utraty życia i miejsca, w których bot utknął albo zginął. Jeśli na jakimś poziomie bot nie umie ułożyć planu, na obrazku ma być widać, dokąd umie dojść i co go zatrzymuje. Wszystkie obrazki ma rysować to jedno polecenie, żeby dało się je odtworzyć. Limit czasu dobierz do wielkości poziomu i zapisz w goal.md, jak go liczysz.

## Krok 7. Plany dla MAP03–MAP05

- Nagranie: 30 min 36 s
- Wynik: plan do wyjścia powstaje na wszystkich pięciu poziomach; bez potworów 20 wyjść na 20 na każdym. Z potworami bot dochodzi do wyjścia tylko na MAP01, na MAP02–MAP05 ginie w każdej grze, bo walka jest dalej ta z pierwszego filmu. Tabela jest w [results.md](../results.md).
- Tag: `odc2-krok-7`

> Na MAP03, MAP04 i MAP05 bot dalej nie rusza z miejsca, bo nie umie ułożyć planu; na obrazkach widać, że zna tylko część każdego z tych poziomów. Doprowadź do tego, żeby plan do wyjścia powstawał na wszystkich pięciu poziomach, tak samo jak na MAP02: z pliku poziomu, bez niczego wpisanego pod konkretny poziom. Sędzią jest test bez potworów w drabince. Walki na razie nie zmieniaj, zajmiemy się nią osobno. Na końcu puść drabinkę, pokaż tabelę i obrazki i powiedz, ile sekund trwa planowanie każdego poziomu. Jeśli któregoś poziomu nie da się zaplanować, powiedz dokładnie, czego w nim bot nie umie obsłużyć.

## Krok 8. Sprawdzian na odłożonych poziomach

- Nagranie: 11 min 12 s
- Wynik: drabinka przyjmuje jednorazowo poziomy MAP06–MAP15, kod bota i planera bez zmian. Tabelę i obrazki sprawdzianu pokazuje film; agent nie zapisał ich w repozytorium, a `run_suite.py --holdout` odtwarza je u Ciebie. Poziomy MAP16–MAP32 zostają zamknięte na następny film.
- Tag: `odc2-krok-8`

> Sprawdzian na koniec części o mapie. Bota i planera już nie zmieniaj; wolno ci ruszyć tylko to, co potrzebne, żeby drabinka przyjęła nowe poziomy. Jednorazowo zmieniam zasadę z goal.md: otwórz poziomy od MAP06 do MAP15, na których bot nie był rozwijany, i puść na nich tę samą drabinkę, z tabelą i obrazkiem na poziom. Poziomy od MAP16 do MAP32 zostają zamknięte na następny odcinek. Po wynikach niczego nie poprawiaj: chcę zobaczyć, co ten kod umie na poziomach, których nie widział. Zapisz w goal.md, które poziomy zostały otwarte.
