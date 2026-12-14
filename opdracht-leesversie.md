# Opdracht: leesversie (rechterkolom) van Bavinck, *Gereformeerde Dogmatiek*

Voor de sessie die de code van de site (calvintomoor.com) kan veranderen. Voorbeeld: § 10 *Bijzondere openbaring*,
A. *Middelen der bijzondere openbaring*. Links staat de tekst van de druk, rechts de leesversie.

## 1. Opmaak
- Laat elke regel rechts zoveel mogelijk op dezelfde hoogte beginnen als de bijbehorende regel links. Nu schuift de
  rechterkolom op, omdat toevoegingen als *(bijzondere openbaring)* en langere woorden de tekst laten doorlopen.
  Het mag per regel of per zin; per alinea is te grof.

## 2. Instellingen van de leesversie (elk aan en uit te zetten)
1. **Hedendaags Nederlands**: spelling en verbuiging (eene → een, zijne → zijn, vertoonen → vertonen,
   waarmede → waarmee, der → van de waar dat natuurlijker leest).
2. **Woordenboeklinks voor Latijn, Grieks en Hebreeuws**: γνωριζειν, ἀποκαλυπτειν, φανερουν, גלה, ראה, ידע,
   *revelatio specialis*, enzovoort.
3. **Bijbelteksten**: elke verwijzing wordt een link (zie 4), met de tekst bij aanwijzen.
4. **Theologisch woordenboek**: termen als *revelatio specialis* gaan naar een uitleg.
5. **Afkortingen uitschrijven**:
   - ni. = nifal, pi. = piël, hi. = hifil, hithp. = hitpaël, pass. = passief, subst. = substantief;
   - H. S. = Heilige Schrift, 4e dr. = 4e druk, v. = volgende, sq. = sequens.
6. **Duits vertalen**: Duitse citaten krijgen een Nederlandse vertaling, zoals nu al gebeurt bij het Latijn.

## 3. Verwijzingen naar oude werken: naar het werk, niet naar de persoon
Bavinck citeert veel uit oude werken. Een verwijzing moet naar dát werk op de site gaan, op de aangehaalde pagina of
plaats, en niet naar de pagina van de auteur.
- `Scholten, L. H. K. 4e dr. I 165 v.` → J. H. Scholten, *De leer der Hervormde Kerk*, 4e druk, deel I, p. 165 v.
- `299. Dogm. Christ. Initia I 26 sq.` → J. H. Scholten, *Dogmaticae Christianae Initia*, deel I, p. 26 v.
- Staat een werk (nog) niet op de site, zet het dan op de lijst om toe te voegen. De eigenaar wil deze werken
  zoveel mogelijk op de site hebben.
- Thomas: `S. Theol. II 2 qu. 171 art. 1` hebben we (nog) niet. Link zolang naar aquinas.cc, naar II-II q. 171 a. 1.

## 4. Bijbellinks: wat nu misgaat
- **Vervolgverwijzingen krijgen geen link.** Na de eerste verwijzing moeten boek en hoofdstuk doorlopen:
  - `Gen. 2:16, 3:8-19, 4:6-16, 6:13, 9:1, 8 v., 32:26 v.`: nu heeft alleen Gen. 2:16 een link. `8 v.` is Gen. 9:8 v.
  - `Ex. 19:9 v.; Num. 7:89; Deut. 5:4; 1 Sam. 3:3 v.`: deze gaan goed.
  - `Mt., 3:17, 17:5`: de komma na "Mt." is een drukfout of OCR-fout; het is Mt. 3:17 en Mt. 17:5. Geen van beide
    heeft nu een link.
  - `Joh. 12:28, 29`: 29 is Joh. 12:29 en heeft nu geen link.
- **Fout: `1 Thess. 3:13`.** De "1" krijgt een link naar `register#bijbel/Lucas/9/1/r`. De parser leest "1" als vers
  bij de Lucas-verwijzing ervoor. Een cijfer (1, 2 of 3) direct vóór een boeknaam (Thess., Tim., Petr., Kor., Sam.,
  Kon., Kron., Joh.) hoort bij die boeknaam en begint een nieuwe verwijzing.

- **Reeksen vallen weg.** `1 Kon. 11:29-39` linkt alleen naar het beginvers. De link moet de hele reeks 29-39
  dragen, net als bij `Gen. 3:8-19` en `4:6-16` hierboven.

Maak tests met precies deze regels.
