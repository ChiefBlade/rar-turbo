# RAR Turbo – användarguide

RAR Turbo är en modifierad version av Kodis RAR-tillägg. Den använder ett index
över filens delar i kompatibla okomprimerade flerpartsarkiv. Det gör att Kodi
kan hitta rätt volym utan att gå igenom varje arkivdel på nytt vid en spolning.
Det kan även snabba upp mappöppning och filmstart. Originalets hantering finns
kvar för arkiv som inte kan använda Turbo.

## Lokalt eller delat index?

- **Lokal användning:** slå på RAR Turbo. Ingen serverkonfiguration krävs.
  Index sparas automatiskt i tilläggets egen userdata-mapp,
  `addon_data/<tilläggs-ID>/rarturbo-index/` (.rti).
- **Flera enheter:** en betrodd server kan publicera .rts-filer med Preindex.
  Klienterna läser dem vid lokal cachemiss och sparar lokal .rti. Lokala index
  har alltid företräde. Delad läsning är valfri och av från början.
- Kodi kontrollerar arkivets metadata när ett index används. Full validering vid
  uppspelning och kontroll vid öppning av varje volym finns kvar. Ett gammalt
  eller oläsbart index kan inte ersätta normal arkivhantering.

## Inställningar – RAR Turbo

| Inställning (engelska) | Funktion |
|---|---|
| Enable RAR Turbo | Aktiverar optimerad indexbaserad läsning. Av återgår till originalet. iOS-testbygget är på från början. |
| Read ahead (experimental) | Buffrar högst 128 KiB för små sekventiella läsningar i en volym. Av som standard; testa separat. Inte Kodis cache eller SMB chunk size. |
| Allow compressed archives | Tillåter originalets tillfälliga uppackning av komprimerade arkiv. Av kan hindra uppspelning. |
| Ask before unpacking large files | Visar en fråga före större uppackningar. |
| Read shared indexes | Frivillig delad läsning på lokal cachemiss. Av som standard. |
| Media root (SMB) | Gemensam rot för medierna, t.ex. smb://server/ när flera delningar finns på samma server. Måste motsvara serverns publiceringsrot. |
| Shared index folder (SMB) | SMB-mappen med publicerade RTS-filer, t.ex. smb://server/RarTurboIndex/. Klientkonto behöver bara läsrättighet. |
| Reuse media SMB login on same server | På som standard. Om Kodis vanliga autentisering misslyckas kan mediasökvägens login återanvändas på exakt samma serveradress. |
| Index SMB username / password | Lämna tomma först. Separat inloggning endast vid behov; överstyr automatisk återanvändning. Lösenordsfältet är dolt, inte krypterad lagring. |
| Archive passwords | Gäller krypterade RAR-arkiv, inte SMB. Ask for archive password frågar efter lösenord. Stored password 1–5 är fördefinierade lösenord att prova. |

Starta om Kodi efter ändringar i Turbo/delat index. Ange aldrig lösenord i
medieroten eller indexmappens sökvägsfält.

## Preindex på servern

Preindex är ett separat Kodi-tillägg som går igenom bibliotekets RAR-filer och
genererar lokala index. Det kan även publicera dem i en separat mapp; det
behöver inte spela upp filmer. Starta med ett litet test:

1. Slå på RAR Turbo i serverns Kodi.
2. I Preindex, välj testläge (Full library av), testgräns t.ex. 5 eller 10.
3. För att publicera även tidigare lokala index: Skip existing av under testet.
4. Ange samma Media root som klienterna, välj en lokal skrivbar output folder
   på servern och slå på Publish shared indexes. Dela mappen över SMB med
   läsrättigheter för klienterna. Endast servern behöver kunna skriva.
5. Aktivera preindexing. Kontrollera resultat och att .rts-filer skapats.
   New räknar nya lokala index, inte antalet publicerade RTS-filer.
6. För normal körning kan Skip existing och Skip deferred vara på. Full library
   behandlar hela biblioteket; Test mode: calculate full library totals ger
   full statistik även vid ett litet test och kan kosta extra tid. Idle delay
   styr väntetiden innan arbetet börjar. Show progress visar förloppet.

## Felsökning

- Kontrollera SMB-åtkomst genom Kodis filhanterare.
- Vid test av delat index: säkerhetskopiera och döp tillfälligt om den aktiva
  lokala indexmappen medan Kodi är stängt. Använd en redan publicerad titel.
- Debugloggen kan visa `shared index restored`, `persistent index restored`,
  `indexed reader active`, `validation checked=` och `shared timings`.
  Den nya timingraden skiljer hämtning, återställning och lokalt sparande.
- Slå av delat index vid problem och starta om. Lokalt Turbo fungerar utan
  delning. Vid kvarstående problem kan Turbo stängas av för originalbeteende.
- Skicka inte råloggar med inloggningsuppgifter. Kodi core kan fortfarande logga
  SMB-sökvägar trots att Turbo inte gör det.
- Ändra inte cache eller SMB chunk size samtidigt som du testar en ny funktion.

## Krediter

Original: spiff och Kodis vfs.rar-bidragsgivare. Turbo-vidareutveckling:
ChiefBlade / RAR Turbo-projektets bidragsgivare.
[Originalprojekt](https://github.com/xbmc/vfs.rar) ·
[RAR Turbo](https://github.com/ChiefBlade/rar-turbo).
Originalets licenser och copyright gäller fortsatt; projektet är fristående.

## Frivillig servervalidering (test 22.0.5.10)

Fungerar via vanligt privat IPv4-nätverk eller VPN, utan Tailscale-krav. Kräver att servern kan kontrollera samtliga volymer lokalt och att RTS-index har publicerats. Inställningen är av som standard. Använd **Jämför med vanlig validering** först; full validering körs då även vid serverträff. Efter verifierad mappning kan testläget stängas av för snabbare mappöppning, Stat och uppspelningsstart. Om tjänsten inte svarar eller saknar rätt index används vanlig validering och lokal indexcache. Per-volymkontroller vid läsning är kvar. Endast hela SMB-värdens medierot stöds initialt. Se [serverkonfiguration](../prototypes/server-validation/LAN-VALIDATION.md). Ingen portvidarebefordran mot internet. Separat slumpmässig nyckel, inte SMB-lösenord.
