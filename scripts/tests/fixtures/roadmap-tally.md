# Roadmapa: tally

Źródło: `sources/koncepcja.md`. F = decyzje i fundamenty, S = kroki widoczne w aplikacji.

### F-01: decyzja: darmowe źródła danych dla GPW, z drogą do płatnych

```yaml
id: F-01
change_id: zrodla-danych
issue:
outcome: decyzja: darmowe źródła danych dla GPW, z drogą do płatnych
deps: []
stack_parent: 
status: done
est_days: 2
owner: me
```

Research bez kodu aplikacji. Notowania, fundamenty, ESPI/EBI, skład indeksów i ETF, dywidendy, ISIN ↔ ticker. Ryzyko: źródła blokujące skrypty (Stooq), limity (archiwum GPW).

### F-02: działający szkielet: docker compose z Elixirem, Postgresem i claude -p na subskrypcji

```yaml
id: F-02
change_id: architektura-uruchamianie
issue:
outcome: działający szkielet: docker compose z Elixirem, Postgresem i claude -p na subskrypcji
deps: [F-01]
stack_parent: 
status: done
est_days: 3
owner: me
```

Podział na serwisy, komunikacja, baza. Ryzyko: autoryzacja subskrypcji Claude w kontenerze, bezpieczeństwo tokenu, warunki na VPS.

### S-01: ekran tickera: kluczowe wskaźniki z kolorami, data aktualizacji, odśwież

```yaml
id: S-01
change_id: ekran-tickera
issue:
outcome: ekran tickera: kluczowe wskaźniki z kolorami, data aktualizacji, odśwież
deps: [F-01, F-02]
stack_parent: 
status: done
est_days: 7
owner: me
```

Refine 2026-11-13: całość w jednym slice, trzy fazy-checkpointy: (a) biuletyn GPW + ISIN↔ticker + lista obserwowanych + ekran; (b) fundamenty z biznesradar dla obserwowanych + banki + pułapka zysku szczytowego; (c) roczna historia kursów + wskaźniki cenowe. Ryzyka: kruchy scraper biznesradar (HTML), wolne uzupełnianie archiwum GPW. Liczy i ocenia Python.

### S-02: portfel: wpłaty, transakcje z kosztami, wynik per ticker z wykresem, dashboard jako start

```yaml
id: S-02
change_id: 
issue:
outcome: portfel: wpłaty, transakcje z kosztami, wynik per ticker z wykresem, dashboard jako start
deps: [S-01]
stack_parent: 
status: todo
est_days: 4
owner: me
```

Dashboard jest ekranem startowym. Koszty wejścia, utrzymania, wyjścia jako parametry.

### S-03: analiza tickera: opłaca się bo… / nie bo…, ryzyko z uzasadnieniem, potwierdzone fakty

```yaml
id: S-03
change_id: 
issue:
outcome: analiza tickera: opłaca się bo… / nie bo…, ryzyko z uzasadnieniem, potwierdzone fakty
deps: [S-01]
stack_parent: 
status: todo
est_days: 4
owner: me
```

claude -p z niezależną weryfikacją twierdzeń (materiał z v0). Pokazujemy tylko potwierdzone fakty.

### S-04: codzienna obserwacja: kod wykrywa nowości, AI ocenia tylko je, e-mail gdy istotne

```yaml
id: S-04
change_id: 
issue:
outcome: codzienna obserwacja: kod wykrywa nowości, AI ocenia tylko je, e-mail gdy istotne
deps: [S-03]
stack_parent: 
status: todo
est_days: 3
owner: me
```

Wybór dostawcy e-mail tutaj. Telefon później.

### S-05: skaner: odsiew wskaźnikami, płytka analiza, 1–3 kandydatów tygodnia

```yaml
id: S-05
change_id: 
issue:
outcome: skaner: odsiew wskaźnikami, płytka analiza, 1–3 kandydatów tygodnia
deps: [S-01, S-03]
stack_parent: 
status: todo
est_days: 4
owner: me
```

Na start węższy obszar GPW; definicja „spółka ma sens” (płynność) w tym slice. Część bez AI (tabela, filtry po ocenach, płynność) wydzielona 2026-11-14 do S-09; tu zostają percentyle per sektor, płytka analiza AI i 1–3 kandydatów tygodnia.

### S-06: benchmark przy tych samych wpłatach i sygnał „do przeglądu”

```yaml
id: S-06
change_id: 
issue:
outcome: benchmark przy tych samych wpłatach i sygnał „do przeglądu”
deps: [S-02]
stack_parent: 
status: todo
est_days: 3
owner: me
```

Reguła w kodzie, argumenty za i przeciw, bez automatycznej rekomendacji.

### S-07: wielkość zakupu z kosztów i sugerowana wpłata

```yaml
id: S-07
change_id: 
issue:
outcome: wielkość zakupu z kosztów i sugerowana wpłata
deps: [S-02]
stack_parent: 
status: todo
est_days: 2
owner: me
```

Koszty IKE ING (spread, TER, przewalutowanie) i próg X% (research w tym slice).

### S-08: utwardzenie źródeł: blokada wyłącza źródło, trend liczby wierszy, porównanie z drugim źródłem

```yaml
id: S-08
change_id: 
issue:
outcome: utwardzenie źródeł: blokada wyłącza źródło, trend liczby wierszy, porównanie z drugim źródłem
deps: [S-01]
stack_parent: 
status: todo
est_days: 2
owner: me
```

Zbiera odłożone zasady 4 i 5 ADR-0001:
- rozpoznanie blokady (także strony blokady GPW z kodem 200) i wyłączenie źródła z powodem widocznym na `/`;
- trend liczby wierszy i porównanie z drugim źródłem dla archiwum dziennego;
- porządki w tekstach błędów GPW (F-02 I-4);
- zatrzymanie wzrostu `market.jobs` przed ~20 tys. zleceń.

Wpisy: notatka F-02 (I-1, I-4) i `inbox/hardening.md` z runu S-01 (I-15…I-18). `est_days` to szacunek do ustalenia w h0-refine.

### S-09: skaner wskaźników: tanie spółki z GPW według wskaźników z S-01

```yaml
id: S-09
change_id: skaner-wskaznikow
issue:
outcome: skaner wskaźników: tanie spółki z GPW według wskaźników z S-01
deps: [S-01]
stack_parent: 
status: todo
est_days: 2
owner: me
```

Strona `/skaner`: tabela całego rynku z wartościami i ocenami z `market.indicators`, filtry po ocenach i płynności,
widok domyślny „tanie”, filtry w adresie, „Obserwuj” w wierszu, linki w górnym pasku. Bez nowej tabeli; jeden indeks.
Ryzyko: banki spoza obserwowanych oceniane progami ogólnymi; fundamenty tylko dla obserwowanych.

## Changes

- 2026-11-10: roadmapa utworzona w h0-refine z docs/koncepcja.md; F-01 i F-02 doprecyzowane, S-01…S-07 do refine przed budową.
- 2026-11-13: F-01 done — ADR-0001 (`<CTX>/adr/0001-zrodla-danych-gpw.md`), research i próbki w slices/zrodla-danych. F-02: dane w Pythonie, AI osobno, wszystko lokalnie (slice.md).
- 2026-11-13: S-01 doprecyzowane w h0-refine (slice `ekran-tickera`, 10 AC, est. 7 dni, buduje na `main`); F-02 zbudowane i scalone do `main` (17d15d9), czekają ręczne sprawdzenia właściciela.
- 2026-11-14: F-02 status → done (scalone do `main` 17d15d9). S-01 zbudowane bez nadzoru (run 2026-11-13-2320): gałąź `h0/ekran-tickera-2026-11-13-2320` @ 0d35305 na `main` @ 17d15d9, 38 commitów, AC-1…AC-10 pokryte testami. Czeka na przegląd i scalenie oraz osiem ręcznych sprawdzeń właściciela: pełna roczna historia, pierwsze fundamenty obserwowanych, ekran banku i spółki niefinansowej, mapowanie całego rynku, pora pliku ETF, sprawozdania banku i ubezpieczyciela. Dodany S-08 (utwardzenie źródeł) dla odłożonych zasad ADR-0001.
- 2026-11-14: S-01 scalone do `main` (eebd951, squash gałęzi `h0/ekran-tickera-2026-11-13-2320` z poprawkami po uwagach: strona Ustawienia, „⚠ ostrożnie”, podpowiedź o niepełnym mapowaniu, szukanie po nazwie). Testy: pytest 210, mix 37/0. Pełna roczna historia uzupełniona na instancji `bin/try`.
- 2026-11-14: S-09 (skaner wskaźników, `skaner-wskaznikow`) doprecyzowane w h0-refine: wydzielone z S-05 bez części AI, zależy tylko od S-01, 9 AC, est. 2 dni, buduje na `main`.
- 2026-11-14: S-09 zbudowane bez nadzoru (run 2026-11-14-0913): gałąź `h0/skaner-wskaznikow-2026-11-14-0913` @ 141bc71 na `main` @ eebd951, 13 commitów, AC-1…AC-9 pokryte testami, migracja `market_0005` (indeks na `market.indicators (as_of)`). Czeka na przegląd i scalenie oraz ręczne sprawdzenie właściciela na `bin/try`: widok „tanie” na prawdziwych danych, próg obrotu, „Obserwuj” z pobraniem fundamentów. Otwarte pytanie U-001 (domyślne 100 tys. zł w aplikacji).
