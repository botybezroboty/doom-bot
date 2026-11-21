# Cel odcinka 2

Ten sam bot ma przechodzić kolejne poziomy Freedoom 2 przez ViZDoom. Przejście oznacza dotarcie do wyjścia i ukończenie poziomu bez śmierci. Przerwanie, błąd i limit czasu nie liczą się jako ukończenie.

## Zasady bota

- Bot jest skryptem regułowym w Pythonie, bez uczenia maszynowego i modeli AI podczas gry. Używa Freedooma 2 dołączonego do ViZDoom. Do wyniku przejść liczą się gry z potworami i bez kodów. Tryb bez potworów służy wyłącznie do osobnego testu nawigacji.
- Przed rozgrywką bot może odczytać pełne dane wybranego poziomu z pliku gry, w tym geometrię i ściany, drzwi, klucze, windy, przełączniki, wyjścia oraz typy i początkowe pozycje potworów.
- W trakcie gry bot może korzystać z obrazu ekranu, własnej pozycji i kierunku patrzenia. Gra może też przekazywać etykiety obiektów wyłącznie wtedy, gdy ich piksele faktycznie widać na ekranie (np. potwór, beczka, broń na podłodze), oraz odczyty HUD-u: życie, pancerz, amunicję i wybraną broń. Bot może pamiętać dane odczytane przed startem i wcześniejsze obserwacje. Pozostałe bieżące informacje spoza ekranu są zabronione, w tym pozycje niewidocznych przeciwników i stan ekwipunku, którego HUD nie pokazuje.
- Współrzędne celów i tras bot wyznacza z danych poziomu i obserwacji. Żadnych ręcznie wpisanych punktów, tras, wyjątków ani reguł działania dla konkretnego poziomu. Bot nie odtwarza zapisanej sekwencji ruchów.

## Zakres i sprawdzanie

- MAP01–MAP05 to poziomy używane do rozwoju. Na jednorazowy sprawdzian kończący część o nawigacji otwarto MAP06–MAP15. Drabinka `run_suite.py --holdout` używa na nich zamrożonego bota i planera z commita `990e80e`. Wyniki nie służą do wprowadzania poprawek.
- MAP16–MAP32 pozostają zamknięte do następnego odcinka. Nie otwieramy ich, nie analizujemy ani nie uruchamiamy.
- Na MAP01–MAP05 sprawdzamy ten sam kod na różnych seedach. Zapisujemy wynik i powtórkę każdej rozgrywki w `replays/`.
- Limit gry w tikach wynosi `max(3500, ceil((szerokość + wysokość) / 2) + 120 * liczba_kroków)`. Szerokość i wysokość to rozpiętość współrzędnych wierzchołków poziomu w pliku WAD, a liczba kroków to liczba zaplanowanych działań w planie z akcjami. Prosta trasa ma zero takich kroków. Minimalny limit to 100 sekund gry przy 35 tikach na sekundę. Większy obszar i dodatkowe działania, takie jak dojazd windy, zwiększają limit. Oba tryby na danym poziomie mają ten sam limit.
- Planer ma osobny budżet. Każdy z dwóch wariantów może sprawdzić do 256 stanów geometrii, czyli konfiguracji drzwi, podłóg i jednorazowych wyzwalaczy. Brak planu lub wyczerpanie budżetu oznacza brak startu, który raportujemy osobno od limitu czasu gry. Czas planowania w drabince obejmuje odczyt WAD-a i przygotowanie jednego planu dla wszystkich prób poziomu.
- Pracujemy lokalnie na branchu `episode-2`. Branch `master` pozostaje bez zmian. Niczego nie wysyłamy na GitHuba.
