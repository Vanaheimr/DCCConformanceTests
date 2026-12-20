<?xml version="1.0" encoding="UTF-8"?>
<!-- Independent Vanaheimr test profile. Run after DCC 3.4.0-rc.4 XSD validation. -->
<sch:schema xmlns:sch="http://purl.oclc.org/dsdl/schematron" queryBinding="xslt2">
  <sch:title>DCC 3.4.0-rc.4 and D-SI 2.3.0 — Vanaheimr conformance profile</sch:title>
  <sch:ns prefix="dcc" uri="https://ptb.de/dcc"/>
  <sch:ns prefix="si" uri="https://ptb.de/si"/>
  <sch:ns prefix="xs" uri="http://www.w3.org/2001/XMLSchema"/>

  <sch:pattern id="measurement-context">
    <sch:rule context="dcc:measurementResults | dcc:measurementResult">
      <sch:report id="METHOD-GLOBAL" role="information" test="dcc:usedMethods">Declared usedMethods for the result group.</sch:report>
      <sch:report id="SOFTWARE-GLOBAL" role="information" test="dcc:usedSoftware">Declared usedSoftware for the result group.</sch:report>
      <sch:report id="CONDITION-GLOBAL" role="information" test="dcc:influenceConditions">Declared influenceConditions for the result group.</sch:report>
    </sch:rule>
    <sch:rule context="dcc:measurementResults//dcc:list[not(ancestor::dcc:metaData)]">
      <sch:report id="METHOD-LIST" role="information" test="dcc:usedMethods">Declared usedMethods for the list.</sch:report>
      <sch:assert id="METHOD-LIST-MISSING" role="error"
          test="ancestor-or-self::*[self::dcc:measurementResults or self::dcc:measurementResult or self::dcc:list]/dcc:usedMethods or not(dcc:quantity[not(dcc:usedMethods)])">At least one list quantity lacks usedMethods.</sch:assert>
      <sch:report id="SOFTWARE-LIST" role="information" test="dcc:usedSoftware">Declared usedSoftware for the list.</sch:report>
      <sch:assert id="SOFTWARE-LIST-MISSING" role="warning"
          test="ancestor-or-self::*[self::dcc:measurementResults or self::dcc:measurementResult or self::dcc:list]/dcc:usedSoftware or not(dcc:quantity[not(dcc:usedSoftware)])">At least one list quantity lacks usedSoftware.</sch:assert>
      <sch:report id="CONDITION-LIST" role="information" test="dcc:influenceConditions">Declared influenceConditions for the list.</sch:report>
      <sch:assert id="CONDITION-LIST-MISSING" role="error"
          test="ancestor-or-self::*[self::dcc:measurementResults or self::dcc:measurementResult or self::dcc:list]/dcc:influenceConditions or not(dcc:quantity[not(dcc:influenceConditions)])">At least one list quantity lacks influenceConditions.</sch:assert>
    </sch:rule>
    <sch:rule context="dcc:result/dcc:data/dcc:quantity">
      <sch:report id="METHOD-LOCAL" role="information" test="dcc:usedMethods">Declared usedMethods for this quantity.</sch:report>
      <sch:assert id="METHOD-MISSING" role="error"
          test="dcc:usedMethods or ancestor::dcc:measurementResult/dcc:usedMethods or ancestor::dcc:measurementResults/dcc:usedMethods">Quantity lacks usedMethods.</sch:assert>
      <sch:report id="SOFTWARE-LOCAL" role="information" test="dcc:usedSoftware">Declared usedSoftware for this quantity.</sch:report>
      <sch:assert id="SOFTWARE-MISSING" role="warning"
          test="dcc:usedSoftware or ancestor::dcc:measurementResult/dcc:usedSoftware or ancestor::dcc:measurementResults/dcc:usedSoftware">Quantity lacks usedSoftware.</sch:assert>
      <sch:report id="CONDITION-LOCAL" role="information" test="dcc:influenceConditions">Declared influenceConditions for this quantity.</sch:report>
      <sch:assert id="CONDITION-MISSING" role="error"
          test="dcc:influenceConditions or ancestor::dcc:measurementResult/dcc:influenceConditions or ancestor::dcc:measurementResults/dcc:influenceConditions">Quantity lacks influenceConditions.</sch:assert>
    </sch:rule>
    <sch:rule context="dcc:measurementResults//dcc:list[not(ancestor::dcc:metaData)]/dcc:quantity">
      <sch:report id="METHOD-ITEM" role="information" test="dcc:usedMethods">Declared usedMethods on a list item.</sch:report>
      <sch:report id="SOFTWARE-ITEM" role="information" test="dcc:usedSoftware">Declared usedSoftware on a list item.</sch:report>
      <sch:report id="CONDITION-ITEM" role="information" test="dcc:influenceConditions">Declared influenceConditions on a list item.</sch:report>
    </sch:rule>
  </sch:pattern>

  <sch:pattern id="identity">
    <sch:rule context="/dcc:digitalCalibrationCertificate">
      <sch:assert id="VERSION" role="error" test="@schemaVersion = '3.4.0-rc.4'">This profile expects DCC 3.4.0-rc.4.</sch:assert>
    </sch:rule>
    <sch:rule context="dcc:*/@id">
      <sch:assert id="ID-UNUSED" role="warning"
          test="some $refs in //dcc:*/@refId satisfies tokenize(normalize-space($refs), '\s+') = normalize-space(.)">No DCC reference targets this ID.</sch:assert>
    </sch:rule>
    <sch:rule context="dcc:*/@refId">
      <sch:let name="ids" value="for $i in //dcc:*/@id return normalize-space($i)"/>
      <sch:assert id="REF-UNKNOWN" role="error"
          test="every $ref in tokenize(normalize-space(.), '\s+') satisfies $ref = $ids">Every reference must resolve to an ID.</sch:assert>
    </sch:rule>
  </sch:pattern>

  <!-- Fixed alpha-2 data from Debian iso-codes 4.18.0-1, ISO 639-2 and 3166-1. -->
  <sch:pattern id="codes">
    <sch:let name="languages" value="tokenize('aa ab ae af ak am an ar as av ay az ba be bg bh bi bm bn bo br bs ca ce ch co cr cs cu cv cy da de dv dz ee el en eo es et eu fa ff fi fj fo fr fy ga gd gl gn gu gv ha he hi ho hr ht hu hy hz ia id ie ig ii ik io is it iu ja jv ka kg ki kj kk kl km kn ko kr ks ku kv kw ky la lb lg li ln lo lt lu lv mg mh mi mk ml mn mr ms mt my na nb nd ne ng nl nn no nr nv ny oc oj om or os pa pi pl ps pt qu rm rn ro ru rw sa sc sd se sg si sk sl sm sn so sq sr ss st su sv sw ta te tg th ti tk tl tn to tr ts tt tw ty ug uk ur uz ve vi vo wa wo xh yi yo za zh zu', ' ')"/>
    <sch:let name="countries" value="tokenize('AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW', ' ')"/>
    <sch:rule context="dcc:usedLangCodeISO639_1">
      <sch:assert id="LANG-USED" role="error" test=". = $languages">Unknown language code.</sch:assert>
      <sch:assert id="LANG-DUPLICATE" role="error" test="not(. = preceding-sibling::dcc:usedLangCodeISO639_1)">Language already declared.</sch:assert>
    </sch:rule>
    <sch:rule context="dcc:mandatoryLangCodeISO639_1">
      <sch:assert id="LANG-MANDATORY" role="error" test=". = $languages">Unknown mandatory language code.</sch:assert>
    </sch:rule>
    <sch:rule context="dcc:countryCodeISO3166_1">
      <sch:assert id="COUNTRY" role="error" test=". = $countries">Unknown country code.</sch:assert>
    </sch:rule>
  </sch:pattern>

  <sch:pattern id="translations">
    <sch:let name="declared" value="distinct-values(//dcc:coreData/dcc:usedLangCodeISO639_1)"/>
    <sch:rule context="dcc:content">
      <sch:assert id="LANG-UNKNOWN" role="error" test="not(@lang) or @lang = $declared">Content language is undeclared.</sch:assert>
      <sch:report id="LANG-ABSENT" role="warning"
          test="not(@lang) and not(../../dcc:name | ../../dcc:further | ../../dcc:referral)">Consider declaring a language for this content.</sch:report>
    </sch:rule>
    <sch:rule context="dcc:*[dcc:content/@lang]">
      <sch:let name="present" value="dcc:content/@lang"/>
      <sch:assert id="LANG-INCOMPLETE" role="error" test="every $lang in $declared satisfies $lang = $present">Missing a declared translation.</sch:assert>
      <sch:assert id="LANG-REPEATED" role="error" test="count($present) = count(distinct-values($present))">Repeated translation language.</sch:assert>
    </sch:rule>
  </sch:pattern>

  <sch:pattern id="administration">
    <sch:rule context="dcc:coreData/dcc:endPerformanceDate">
      <sch:assert id="DATE-ORDER" role="error" test="xs:date(.) ge xs:date(../dcc:beginPerformanceDate)">Performance ends before it starts.</sch:assert>
    </sch:rule>
    <sch:rule context="dcc:release">
      <sch:assert id="RELEASE" role="error" test="matches(., '^[A-Za-z] ?[0-9]{1,3}(\.[0-9]{1,3}){0,3}$')">Expected a letter and one to four numeric version parts.</sch:assert>
    </sch:rule>
  </sch:pattern>

  <sch:pattern id="relative">
    <!-- The deprecated form expects a companion expanded uncertainty. Current
         relative uncertainties are independent and may be standard or expanded. -->
    <sch:rule context="dcc:quantity/dcc:relativeUncertainty | dcc:quantity/dcc:uncertainties/dcc:uncertainty/dcc:relativeUncertainty">
      <sch:let name="q" value="ancestor::dcc:quantity[1]"/>
      <sch:let name="single" value="dcc:relativeUncertaintySingle | dcc:relativeUncertaintyValue"/>
      <sch:let name="series" value="dcc:relativeUncertaintyXmlList/si:valueXMLList | dcc:relativeUncertaintyValueXMLList"/>
      <sch:let name="size" value="count(tokenize(normalize-space($q/si:realListXMLList/si:valueXMLList), '\s+'))"/>
      <sch:let name="record" value="$q/si:real/si:measurementUncertaintyUnivariate"/>
      <sch:let name="absolute" value="$q/si:real/si:expandedUnc/si:uncertainty | $record/si:expandedMU/si:valueExpandedMU"/>
      <sch:let name="x" value="$q/si:real/si:value"/>
      <sch:let name="relative" value="dcc:relativeUncertaintySingle/si:value"/>
      <sch:let name="unit" value="dcc:relativeUncertaintySingle/si:unit"/>
      <sch:let name="factor" value="if ($unit = '\percent') then 100 else if ($unit = '\ppm') then 1000000 else 1"/>
      <sch:assert id="REL-LIST-BASE" role="error"
          test="not(dcc:relativeUncertaintyXmlList) or $q/si:realListXMLList/(si:expandedUncXMLList | si:measurementUncertaintyUnivariateXMLList/si:expandedMUXMLList)">Deprecated relative list requires expanded uncertainties.</sch:assert>
      <sch:assert id="REL-BASE" role="error" test="not($relative) or $absolute">Deprecated relative scalar requires expanded uncertainty.</sch:assert>
      <sch:assert id="REL-SCALAR" role="error" test="not($single) or $q/si:real">Scalar relative uncertainty requires a real scalar.</sch:assert>
      <sch:assert id="REL-LIST" role="error" test="not($series) or $q/si:realListXMLList">Relative vector requires a compact real list.</sch:assert>
      <sch:assert id="REL-RATIO" role="warning"
          test="if ($relative castable as xs:decimal and $absolute castable as xs:decimal and $x castable as xs:decimal and $unit = ('\one', '\percent', '\ppm'))
                then xs:decimal($x) ne 0 and xs:decimal($relative) * abs(xs:decimal($x)) = xs:decimal($absolute) * $factor
                else true()">Check the deprecated relative value against the magnitude of the reading, including rounding and zero.</sch:assert>
      <sch:assert id="REL-COUNT" role="error" test="not($series) or $size = 0 or count(tokenize(normalize-space($series), '\s+')) = (1, $size)">Provide one relative uncertainty or one per reading.</sch:assert>
      <sch:assert id="REL-PARAMETERS" role="error"
          test="every $v in (si:unitRelativeUncertaintyXMLList, si:coverageFactorXMLList, si:coverageProbabilityXMLList, si:distributionXMLList)
                satisfies count(tokenize(normalize-space($v), '\s+')) = (1, $size)">Relative parameters must be shared or match the readings.</sch:assert>
      <!-- Check the significand so rounding to negative zero cannot hide a negative input. -->
      <sch:assert id="REL-SIGN" role="error"
          test="every $v in (dcc:relativeUncertaintyValue, $relative, tokenize(normalize-space($series), '\s+'))
                satisfies not(matches(normalize-space($v), '^-[0.]*[1-9]'))">Uncertainty magnitudes cannot be negative.</sch:assert>
    </sch:rule>
  </sch:pattern>

  <sch:pattern id="vectors">
    <sch:rule context="si:realListXMLList">
      <sch:let name="size" value="count(tokenize(normalize-space(si:valueXMLList), '\s+'))"/>
      <sch:let name="mu" value="si:expandedUncXMLList | si:coverageIntervalXMLList | si:measurementUncertaintyUnivariateXMLList/*"/>
      <sch:assert id="MU-COUNT" role="error"
          test="every $v in $mu/(si:uncertaintyXMLList | si:standardUncXMLList | si:valueExpandedMUXMLList | si:valueStandardMUXMLList)
                satisfies count(tokenize(normalize-space($v), '\s+')) = (1, $size)">Uncertainty count must be one or match the readings.</sch:assert>
      <sch:assert id="MU-PARAMETERS" role="error"
          test="every $v in $mu/(si:coverageFactorXMLList | si:coverageProbabilityXMLList | si:distributionXMLList | si:degreesOfFreedomXMLList | si:intervalMinXMLList | si:intervalMaxXMLList)
                satisfies count(tokenize(normalize-space($v), '\s+')) = (1, $size)">Uncertainty parameters must be shared or match the readings.</sch:assert>
    </sch:rule>
    <sch:rule context="si:real/si:unit">
      <sch:assert id="UNIT-SCALAR" role="error" test="matches(., '^\S+$')">Expected one nonempty unit token.</sch:assert>
    </sch:rule>
    <sch:rule context="si:unitXMLList[../si:valueXMLList]">
      <sch:let name="units" value="tokenize(normalize-space(.), '\s+')"/>
      <sch:assert id="UNIT-COUNT" role="error" test="count($units) = (1, count(tokenize(normalize-space(../si:valueXMLList), '\s+')))">Unit count must be one or match the readings.</sch:assert>
      <sch:report id="UNIT-REPEATED" role="warning" test="count($units) gt 1 and count(distinct-values($units)) = 1">One shared unit would suffice.</sch:report>
    </sch:rule>
  </sch:pattern>

  <sch:pattern id="custom-units">
    <sch:rule context="si:hybrid/si:real/si:unit">
      <sch:assert id="UNIT-UNDECLARED" role="error"
          test="not(starts-with(., '|')) or . = //dcc:statement/dcc:nonSIUnit">Declare this non-SI unit in a statement.</sch:assert>
    </sch:rule>
    <sch:rule context="dcc:nonSIUnit">
      <sch:assert id="UNIT-DEFINITION" role="error" test="../dcc:nonSIDefinition">Missing non-SI definition.</sch:assert>
    </sch:rule>
    <sch:rule context="dcc:nonSIDefinition">
      <sch:assert id="UNIT-NAME" role="error" test="../dcc:nonSIUnit">Missing non-SI unit.</sch:assert>
    </sch:rule>
  </sch:pattern>

  <sch:pattern id="token-spacing">
    <sch:rule context="si:valueXMLList">
      <sch:assert id="SPACE-VALUES" role="error" test="string-length(.) gt 0 and string(.) = normalize-space(.)">Use one space between tokens and no outer whitespace.</sch:assert>
    </sch:rule>
    <sch:rule context="si:unitXMLList">
      <sch:assert id="SPACE-UNITS" role="error" test="string-length(.) gt 0 and string(.) = normalize-space(.)">Use one space between tokens and no outer whitespace.</sch:assert>
    </sch:rule>
    <sch:rule context="si:labelXMLList">
      <sch:assert id="SPACE-LABELS" role="error" test="string-length(.) gt 0 and string(.) = normalize-space(.)">Use one space between tokens and no outer whitespace.</sch:assert>
    </sch:rule>
    <sch:rule context="si:dateTimeXMLList">
      <sch:assert id="SPACE-DATES" role="error" test="string-length(.) gt 0 and string(.) = normalize-space(.)">Use one space between tokens and no outer whitespace.</sch:assert>
    </sch:rule>
    <sch:rule context="si:uncertaintyXMLList | si:valueExpandedMUXMLList">
      <sch:assert id="SPACE-EXPANDED" role="error" test="string-length(.) gt 0 and string(.) = normalize-space(.)">Use one space between tokens and no outer whitespace.</sch:assert>
    </sch:rule>
    <sch:rule context="si:coverageFactorXMLList">
      <sch:assert id="SPACE-FACTOR" role="error" test="string-length(.) gt 0 and string(.) = normalize-space(.)">Use one space between tokens and no outer whitespace.</sch:assert>
    </sch:rule>
    <sch:rule context="si:coverageProbabilityXMLList">
      <sch:assert id="SPACE-PROBABILITY" role="error" test="string-length(.) gt 0 and string(.) = normalize-space(.)">Use one space between tokens and no outer whitespace.</sch:assert>
    </sch:rule>
    <sch:rule context="si:distributionXMLList">
      <sch:assert id="SPACE-DISTRIBUTION" role="error" test="string-length(.) gt 0 and string(.) = normalize-space(.)">Use one space between tokens and no outer whitespace.</sch:assert>
    </sch:rule>
    <sch:rule context="si:standardUncXMLList | si:valueStandardMUXMLList">
      <sch:assert id="SPACE-STANDARD" role="error" test="string-length(.) gt 0 and string(.) = normalize-space(.)">Use one space between tokens and no outer whitespace.</sch:assert>
    </sch:rule>
    <sch:rule context="si:intervalMinXMLList">
      <sch:assert id="SPACE-MIN" role="error" test="string-length(.) gt 0 and string(.) = normalize-space(.)">Use one space between tokens and no outer whitespace.</sch:assert>
    </sch:rule>
    <sch:rule context="si:intervalMaxXMLList">
      <sch:assert id="SPACE-MAX" role="error" test="string-length(.) gt 0 and string(.) = normalize-space(.)">Use one space between tokens and no outer whitespace.</sch:assert>
    </sch:rule>
    <sch:rule context="dcc:dateTimeXMLList">
      <sch:assert id="SPACE-DCC-DATES" role="error" test="string-length(.) gt 0 and string(.) = normalize-space(.)">Use one space between tokens and no outer whitespace.</sch:assert>
    </sch:rule>
    <sch:rule context="dcc:conformityXMLList">
      <sch:assert id="SPACE-STATUS" role="error" test="string-length(.) gt 0 and string(.) = normalize-space(.)">Use one space between tokens and no outer whitespace.</sch:assert>
    </sch:rule>
    <sch:rule context="dcc:*/@refType">
      <sch:assert id="SPACE-REFTYPE" role="error" test="string-length(.) gt 0 and string(.) = normalize-space(.)">Use one space between tokens and no outer whitespace.</sch:assert>
    </sch:rule>
    <sch:rule context="dcc:*/@refId">
      <sch:assert id="SPACE-REFID" role="error" test="string-length(.) gt 0 and string(.) = normalize-space(.)">Use one space between tokens and no outer whitespace.</sch:assert>
    </sch:rule>
    <sch:rule context="dcc:relativeUncertaintyValueXMLList | si:unitRelativeUncertaintyXMLList">
      <sch:assert id="SPACE-RELATIVE" role="error" test="string-length(.) gt 0 and string(.) = normalize-space(.)">Use one space between tokens and no outer whitespace.</sch:assert>
    </sch:rule>
  </sch:pattern>
</sch:schema>
