<?xml version="1.0" encoding="UTF-8"?>
<!-- Independent Vanaheimr test profile. Run after DCC 3.4.0-rc.4 XSD validation. -->
<sch:schema xmlns:sch="http://purl.oclc.org/dsdl/schematron" queryBinding="xslt2"
            xmlns:xsl="http://www.w3.org/1999/XSL/Transform" xmlns:m="urn:vanaheimr:dcc:metrology"
            xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:si="https://ptb.de/si">
  <sch:title>DCC 3.4.0-rc.4 and D-SI 2.3.0 — Vanaheimr conformance profile</sch:title>
  <sch:ns prefix="dcc" uri="https://ptb.de/dcc"/>
  <sch:ns prefix="si" uri="https://ptb.de/si"/>
  <sch:ns prefix="xs" uri="http://www.w3.org/2001/XMLSchema"/>
  <sch:ns prefix="m" uri="urn:vanaheimr:dcc:metrology"/>

  <!-- Exact comparisons on finite D-SI decimals. Separate the sign, decimal
       order and normalized significand so even 1e-500 needs no binary float. -->
  <xsl:function name="m:tokens" as="xs:string*">
    <xsl:param name="nodes" as="item()*"/>
    <xsl:sequence select="for $n in $nodes return tokenize(normalize-space($n), '\s+')"/>
  </xsl:function>
  <xsl:function name="m:number" as="xs:decimal*">
    <xsl:param name="value" as="xs:string?"/>
    <xsl:param name="shift" as="xs:integer"/>
    <xsl:if test="matches($value, '^[+-]?([0-9]+(\.[0-9]*)?|\.[0-9]+)([eE][+-]?[0-9]+)?$')">
      <xsl:variable name="parts" select="tokenize(replace($value, '^[+-]', ''), '[eE]')"/>
      <xsl:variable name="digits" select="replace(replace($parts[1], '\.', ''), '^0+', '')"/>
      <xsl:variable name="power" select="$shift + xs:integer(($parts[2], '0')[1]) + string-length($digits) - string-length(substring-after($parts[1], '.'))"/>
      <xsl:sequence select="if ($digits = '') then (0,0,0) else
          (if (starts-with($value,'-')) then -1 else 1, $power, xs:decimal(concat('0.', $digits)))"/>
    </xsl:if>
  </xsl:function>
  <xsl:function name="m:compare" as="xs:integer?">
    <xsl:param name="a" as="xs:decimal*"/>
    <xsl:param name="b" as="xs:decimal*"/>
    <xsl:sequence select="if (empty($a) or empty($b)) then ()
        else if ($a[1] ne $b[1]) then (if ($a[1] lt $b[1]) then -1 else 1)
        else if ($a[2] eq $b[2] and $a[3] eq $b[3]) then 0
        else if ($a[2] lt $b[2] or ($a[2] eq $b[2] and $a[3] lt $b[3])) then -xs:integer($a[1])
        else xs:integer($a[1])"/>
  </xsl:function>
  <xsl:function name="m:cmp" as="xs:integer?">
    <xsl:param name="a" as="xs:string?"/>
    <xsl:param name="b" as="xs:string?"/>
    <xsl:sequence select="m:compare(m:number($a,0),m:number($b,0))"/>
  </xsl:function>
  <xsl:function name="m:at" as="xs:string?">
    <xsl:param name="values" as="xs:string*"/>
    <xsl:param name="i" as="xs:integer"/>
    <xsl:sequence select="if (count($values) = 1) then $values else $values[$i]"/>
  </xsl:function>
  <!-- Compact columns may be split into several value/unit chunks. Flatten once. -->
  <xsl:function name="m:matrix" as="element(m:column)*">
    <xsl:param name="columns" as="element()*"/>
    <xsl:for-each select="$columns">
      <m:column>
        <xsl:for-each select="si:covariance | si:covarianceXMLList">
          <xsl:variable name="units" select="m:tokens(si:unit | si:unitXMLList)"/>
          <xsl:for-each select="m:tokens(si:value | si:valueXMLList)">
            <m:cell v="{.}" u="{m:at($units,position())}"/>
          </xsl:for-each>
        </xsl:for-each>
      </m:column>
    </xsl:for-each>
  </xsl:function>
  <xsl:function name="m:product" as="xs:decimal*">
    <xsl:param name="a" as="xs:decimal*"/>
    <xsl:param name="b" as="xs:decimal*"/>
    <xsl:sequence select="if (empty($a) or empty($b)) then ()
                          else m:number(string($a[3] * $b[3]),xs:integer($a[2] + $b[2]))"/>
  </xsl:function>
  <xsl:function name="m:bound" as="xs:boolean">
    <xsl:param name="a" as="element()"/>
    <xsl:param name="b" as="element()"/>
    <xsl:param name="c" as="element()"/>
    <xsl:variable name="x" select="m:number($a/@v,0)"/>
    <xsl:variable name="y" select="m:number($b/@v,0)"/>
    <xsl:variable name="z" select="m:number($c/@v,0)"/>
    <xsl:sequence select="not($a/@u = $b/@u and $a/@u = $c/@u and $x[1] ge 0 and $y[1] ge 0
                          and m:compare(m:product($z,$z),m:product($x,$y)) = 1)"/>
  </xsl:function>
  <!-- Fraction-free symmetric elimination. Each trailing block is a positive
       multiple of the Schur complement. A zero pivot forces a zero row.
       Skip that row without changing the last nonzero Bareiss divisor. -->
  <xsl:function name="m:eliminate" as="xs:boolean">
    <xsl:param name="a" as="xs:integer*"/>
    <xsl:param name="n" as="xs:integer"/>
    <xsl:param name="previous" as="xs:integer"/>
    <xsl:variable name="p" select="$a[1]"/>
    <xsl:choose>
      <xsl:when test="$p lt 0 or ($p eq 0 and (some $j in 2 to $n satisfies $a[$j] ne 0))">
        <xsl:sequence select="false()"/>
      </xsl:when>
      <xsl:when test="$n eq 1"><xsl:sequence select="true()"/></xsl:when>
      <xsl:otherwise>
        <xsl:variable name="next" as="xs:integer*" select="
          for $i in 1 to ($n - 1), $j in 2 to $n return
          if ($p eq 0) then $a[$i*$n + $j]
          else ($p * $a[$i*$n + $j] - $a[$i*$n + 1] * $a[$j]) idiv $previous"/>
        <xsl:sequence select="m:eliminate($next,$n - 1,if ($p eq 0) then $previous else $p)"/>
      </xsl:otherwise>
    </xsl:choose>
  </xsl:function>
  <!-- Like units are comparable directly. For mixed coordinates accept
       literal squared units on the diagonal and their products off diagonal. -->
  <xsl:function name="m:coordinate" as="xs:string?">
    <xsl:param name="unit" as="xs:string"/>
    <xsl:sequence select="if ($unit = '\one') then ''
        else if (matches($unit, '^(\\(quecto|ronto|yocto|zepto|atto|femto|pico|nano|micro|milli|centi|deci|deca|hecto|kilo|mega|giga|tera|peta|exa|zetta|ronna|yotta|quetta))?\\[a-zA-Z]+\\tothe\{2\}$'))
        then substring-before($unit,'\tothe{2}') else ()"/>
  </xsl:function>
  <xsl:function name="m:compatible" as="xs:boolean">
    <xsl:param name="a" as="xs:string"/>
    <xsl:param name="b" as="xs:string"/>
    <xsl:param name="c" as="xs:string"/>
    <xsl:variable name="x" select="m:coordinate($a)"/>
    <xsl:variable name="y" select="m:coordinate($b)"/>
    <xsl:sequence select="$c ne '' and (($a = $b and $b = $c) or
        (exists($x) and exists($y) and $c = (concat($x,$y),concat($y,$x))))"/>
  </xsl:function>
  <xsl:function name="m:order" as="xs:integer">
    <xsl:param name="value" as="xs:string"/>
    <xsl:sequence select="xs:integer((m:number($value,0)[2],0)[1])"/>
  </xsl:function>
  <xsl:function name="m:psd" as="xs:string">
    <xsl:param name="cols" as="element(m:column)*"/>
    <xsl:variable name="n" select="count($cols)"/>
    <!-- Rescale coordinate i by 10^(-shift[i]). Congruence preserves PSD
         and avoids expanding large differences in coordinate scales. -->
    <xsl:variable name="shifts" as="xs:integer*" select="for $i in 1 to $n return
        (m:order($cols[$i]/m:cell[$i]/@v) idiv 2)"/>
    <xsl:variable name="cells" as="element(m:value)*">
      <xsl:for-each select="for $col in $cols return $col/m:cell">
        <xsl:variable name="v" select="m:number(@v,0)"/>
        <xsl:if test="exists($v)">
          <xsl:variable name="digits" select="substring-after(string($v[3]),'.')"/>
          <xsl:variable name="i" select="1 + ((position() - 1) idiv $n)"/>
          <xsl:variable name="j" select="1 + ((position() - 1) mod $n)"/>
          <m:value d="{if ($v[1] eq 0) then 0 else xs:integer($digits) * $v[1]}" e="{$v[2] - string-length($digits) - $shifts[$i] - $shifts[$j]}"/>
        </xsl:if>
      </xsl:for-each>
    </xsl:variable>
    <xsl:variable name="orders" select="for $c in $cells[@d != '0'] return xs:integer($c/@e)"/>
    <xsl:variable name="base" select="min($orders)"/>
    <xsl:choose>
      <xsl:when test="count($cells) ne $n*$n or (some $i in 1 to $n, $j in 1 to $n satisfies
          not(m:compatible($cols[$i]/m:cell[$i]/@u,$cols[$j]/m:cell[$j]/@u,$cols[$i]/m:cell[$j]/@u)))">
        <xsl:sequence select="'unknown'"/>
      </xsl:when>
      <xsl:when test="some $i in 1 to $n, $j in 1 to ($i - 1) satisfies
          m:cmp($cols[$i]/m:cell[$j]/@v,$cols[$j]/m:cell[$i]/@v) ne 0">
        <xsl:sequence select="'invalid'"/>
      </xsl:when>
      <xsl:when test="empty($orders)"><xsl:sequence select="'valid'"/></xsl:when>
      <xsl:when test="max($orders) - $base gt 4096"><xsl:sequence select="'unknown'"/></xsl:when>
      <xsl:otherwise>
        <xsl:variable name="a" select="for $c in $cells return if ($c/@d = '0') then 0 else
           xs:integer(concat($c/@d,string-join(for $k in 1 to (xs:integer($c/@e) - $base) return '0','')))"/>
        <xsl:sequence select="if (m:eliminate($a,$n,1)) then 'valid' else 'invalid'"/>
      </xsl:otherwise>
    </xsl:choose>
  </xsl:function>
  <xsl:function name="m:base" as="xs:string">
    <xsl:param name="unit" as="xs:string?"/>
    <xsl:sequence select="if (matches($unit, '^\\((quecto|ronto|yocto|zepto|atto|femto|pico|nano|micro|milli|centi|deci|deca|hecto|kilo|mega|giga|tera|peta|exa|zetta|yotta|ronna|quetta)\\)?(volt|ampere|watt|ohm|metre|second|hertz|gram|kelvin|pascal|joule|newton)$'))
                         then tokenize($unit,'\\')[last()] else ''"/>
  </xsl:function>
  <xsl:function name="m:scaled" as="xs:decimal*">
    <xsl:param name="item" as="element()"/>
    <xsl:variable name="prefix" select="tokenize($item/si:unit,'\\')[2]"/>
    <xsl:variable name="index" select="index-of(('quecto','ronto','yocto','zepto','atto','femto','pico','nano','micro','milli','centi','deci','deca','hecto','kilo','mega','giga','tera','peta','exa','zetta','yotta','ronna','quetta'),$prefix)"/>
    <xsl:sequence select="m:number(normalize-space($item/si:value), ((-30,-27,-24,-21,-18,-15,-12,-9,-6,-3,-2,-1,1,2,3,6,9,12,15,18,21,24,27,30)[position() = $index],0)[1])"/>
  </xsl:function>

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
      <sch:let name="shift" value="if ($unit = '\percent') then -2 else if ($unit = '\ppm') then -6 else 0"/>
      <sch:let name="xn" value="m:number(normalize-space($x), 0)"/>
      <sch:let name="rn" value="m:number(normalize-space($relative), $shift)"/>
      <sch:let name="an" value="m:number(normalize-space($absolute), 0)"/>
      <sch:assert id="REL-LIST-BASE" role="error"
          test="not(dcc:relativeUncertaintyXmlList) or $q/si:realListXMLList/(si:expandedUncXMLList | si:measurementUncertaintyUnivariateXMLList/si:expandedMUXMLList)">Deprecated relative list requires expanded uncertainties.</sch:assert>
      <sch:assert id="REL-BASE" role="error" test="not($relative) or $absolute">Deprecated relative scalar requires expanded uncertainty.</sch:assert>
      <sch:assert id="REL-SCALAR" role="error" test="not($single) or $q/si:real">Scalar relative uncertainty requires a real scalar.</sch:assert>
      <sch:assert id="REL-LIST" role="error" test="not($series) or $q/si:realListXMLList">Relative vector requires a compact real list.</sch:assert>
      <sch:assert id="REL-RATIO" role="warning"
          test="if (exists($rn) and exists($an) and exists($xn) and $unit = ('\one', '\percent', '\ppm'))
                then $xn[1] ne 0 and $rn[1] eq $an[1] and m:compare(m:product($rn, $xn), $an) eq 0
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
          test="every $v in $mu/(si:coverageFactorXMLList | si:coverageProbabilityXMLList | si:distributionXMLList | si:distrParameter1XMLList | si:distrParameter2XMLList | si:degreesOfFreedomXMLList | si:intervalMinXMLList | si:intervalMaxXMLList)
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

  <sch:pattern id="intervals">
    <sch:rule context="si:realInterval | si:realIntervalXMLList">
      <sch:let name="lo" value="m:tokens(si:valueLowerBoundIncluded | si:valueLowerBoundExcluded | si:valueLowerBoundIncludedXMLList | si:valueLowerBoundExcludedXMLList)"/>
      <sch:let name="hi" value="m:tokens(si:valueUpperBoundIncluded | si:valueUpperBoundExcluded | si:valueUpperBoundIncludedXMLList | si:valueUpperBoundExcludedXMLList)"/>
      <sch:let name="open" value="si:valueLowerBoundExcluded | si:valueUpperBoundExcluded | si:valueLowerBoundExcludedXMLList | si:valueUpperBoundExcludedXMLList"/>
      <sch:let name="cmp" value="if (count($lo) = count($hi)) then (for $i in 1 to count($lo) return m:cmp($lo[$i],$hi[$i])) else ()"/>
      <sch:assert id="RANGE-COUNT" role="error" test="exists($lo) and count($lo) = count($hi)">Provide one lower and upper bound per interval.</sch:assert>
      <sch:assert id="RANGE-ORDER" role="error" test="not($cmp = 1)">An interval starts above its upper bound.</sch:assert>
      <sch:assert id="RANGE-EMPTY" role="error" test="not($open and $cmp = 0)">Equal bounds require two inclusive endpoints.</sch:assert>
      <sch:assert id="RANGE-UNITS" role="error" test="not(si:unitXMLList) or count(m:tokens(si:unitXMLList)) = (1,count($lo))">Provide one shared unit or one per interval.</sch:assert>
    </sch:rule>
    <sch:rule context="si:coverageIntervalMU | si:coverageInterval | si:coverageIntervalMUXMLList | si:coverageIntervalXMLList">
      <sch:let name="lo" value="m:tokens(si:intervalMin | si:intervalMinXMLList)"/>
      <sch:let name="hi" value="m:tokens(si:intervalMax | si:intervalMaxXMLList)"/>
      <sch:let name="owner" value="ancestor::*[self::si:real or self::si:realList or self::si:realListXMLList][1]"/>
      <sch:let name="x" value="m:tokens($owner/(si:value | si:valueXMLList | si:real/si:value))"/>
      <sch:let name="n" value="max((1,count($x)))"/>
      <sch:let name="rows" value="if (count($lo) = (1,$n) and count($hi) = (1,$n)) then 1 to $n else ()"/>
      <sch:assert id="MU-ORDER" role="error"
          test="not(some $i in $rows satisfies m:cmp(m:at($lo,$i),m:at($hi,$i)) = 1)">Coverage interval bounds are reversed.</sch:assert>
      <sch:report id="MU-OUTSIDE" role="warning"
          test="some $i in $rows satisfies m:cmp(m:at($lo,$i),m:at($hi,$i)) le 0 and
                (m:cmp($x[$i],m:at($lo,$i)) = -1 or m:cmp($x[$i],m:at($hi,$i)) = 1)">Check the estimate outside its coverage interval.</sch:report>
    </sch:rule>
    <sch:rule context="dcc:uncertainty/dcc:relativeUncertainty">
      <sch:assert id="REL-COVERAGE" role="warning"
          test="count(si:coverageFactor | si:coverageProbability | si:distribution | si:coverageFactorXMLList | si:coverageProbabilityXMLList | si:distributionXMLList) = (0,3)">For expanded relative uncertainty supply factor, probability and distribution together.</sch:assert>
    </sch:rule>
  </sch:pattern>

  <sch:pattern id="measurement-series">
    <sch:rule context="si:realList/si:real | si:complexList/si:complex">
      <sch:assert id="LIST-UNIT" role="error" test="count(si:unit | ../si:listUnit) = 1">Provide the unit either on the list or on this member.</sch:assert>
      <sch:assert id="LIST-PHASE" role="error" test="not(si:valuePhase) or count(si:unitPhase | ../si:listUnitPhase) = 1">Provide exactly one phase unit for a polar list member.</sch:assert>
    </sch:rule>
    <sch:rule context="si:realListXMLList | si:complexListXMLList">
      <sch:let name="n" value="count(m:tokens(si:valueXMLList | si:valueRealXMLList | si:valueMagnitudeXMLList))"/>
      <sch:let name="ids" value="m:tokens(si:uniqueIDXMLList)"/>
      <sch:assert id="SERIES-METADATA" role="error"
          test="every $v in (si:labelXMLList,si:significantDigitXMLList,si:dateTimeXMLList,si:quantityTypeSIDFXMLList,si:quantityTypeQUDTXMLList,si:unitPidSIDFXMLList,si:unitPidQUDTXMLList)
                satisfies count(m:tokens($v)) = (1,$n)">Metadata must be shared or aligned with all readings.</sch:assert>
      <sch:assert id="SERIES-IDS" role="error" test="not(si:uniqueIDXMLList) or (count($ids) = $n and count(distinct-values($ids)) = $n)">Each reading needs a distinct identifier when IDs are supplied.</sch:assert>
      <sch:assert id="COMPLEX-COUNT" role="error" test="not(self::si:complexListXMLList) or ($n gt 0 and count(m:tokens(si:valueImagXMLList | si:valuePhaseXMLList)) = $n)">Both complex coordinates must have the same nonzero count.</sch:assert>
      <sch:assert id="COMPLEX-UNITS" role="error" test="not(self::si:complexListXMLList) or (every $u in (si:unitXMLList,si:unitPhaseXMLList) satisfies count(m:tokens($u)) = (1,$n))">Complex unit lists must be shared or aligned with all readings.</sch:assert>
    </sch:rule>
    <sch:rule context="si:complex/si:uniqueIDXMLList">
      <sch:let name="ids" value="m:tokens(.)"/>
      <sch:assert id="COMPLEX-IDS" role="error" test="count($ids) = 2 and count(distinct-values($ids)) = 2">A complex quantity needs two distinct coordinate IDs when supplied.</sch:assert>
    </sch:rule>
    <sch:rule context="si:valueMagnitude | si:valueMagnitudeXMLList">
      <sch:assert id="POLAR-SIGN" role="error" test="not(some $v in m:tokens(.) satisfies m:cmp($v,'0') = -1)">Polar magnitudes cannot be negative.</sch:assert>
    </sch:rule>
  </sch:pattern>

  <sch:pattern id="uncertainty-links">
    <sch:let name="declaredIDs" value="m:tokens(//si:uniqueID | //si:uniqueIDXMLList)"/>
    <sch:rule context="si:dependenciesMU">
      <sch:let name="inputs" value="m:tokens(si:inputQuantityID)"/>
      <sch:assert id="DEP-COUNT" role="error" test="exists($inputs) and count($inputs) = count(m:tokens(si:valueContributionMU))">Provide one signed contribution per input ID.</sch:assert>
      <sch:assert id="DEP-DUPLICATE" role="error" test="count(distinct-values($inputs)) = count($inputs)">Dependency inputs must be distinct.</sch:assert>
      <sch:assert id="DEP-SELF" role="error" test="not(ancestor::si:real[1]/si:uniqueID = $inputs)">A result cannot depend directly on its own ID.</sch:assert>
      <sch:report id="DEP-EXTERNAL" role="warning" test="some $v in $inputs satisfies not($v = $declaredIDs)">An input quantity ID cannot be resolved in this document.</sch:report>
    </sch:rule>
    <sch:rule context="si:correlations">
      <sch:let name="targets" value="m:tokens(si:correlatedQuantityID)"/>
      <sch:let name="coeff" value="m:tokens(si:valueCorrelation)"/>
      <sch:assert id="CORR-COUNT" role="error" test="exists($targets) and count($targets) = count($coeff)">Provide one correlation coefficient per target ID.</sch:assert>
      <sch:assert id="CORR-DUPLICATE" role="error" test="count(distinct-values($targets)) = count($targets)">Correlation targets must be distinct.</sch:assert>
      <sch:report id="CORR-EXTERNAL" role="warning" test="some $v in $targets satisfies not($v = $declaredIDs)">A correlation target cannot be resolved in this document.</sch:report>
    </sch:rule>
  </sch:pattern>

  <sch:pattern id="covariance">
    <sch:rule context="si:covarianceMatrix | si:covarianceMatrixXMLList">
      <sch:let name="cols" value="m:matrix(si:column | si:columnXMLList)"/>
      <sch:let name="n" value="count($cols)"/>
      <sch:let name="square" value="$n gt 0 and (every $col in $cols satisfies count($col/m:cell) = $n)"/>
      <sch:let name="rows" value="if ($square) then 1 to $n else ()"/>
      <sch:let name="owner" value="ancestor::*[self::si:complex or self::si:realList or self::si:realListXMLList][1]"/>
      <sch:let name="dimension" value="if ($owner/self::si:complex) then 2 else if ($owner/self::si:realList) then count($owner/si:real)
                            else if ($owner/self::si:realListXMLList) then count(m:tokens($owner/si:valueXMLList)) else $n"/>
      <sch:let name="negative" value="some $i in $rows satisfies m:cmp($cols[$i]/m:cell[$i]/@v,'0') = -1"/>
      <sch:let name="asymmetric" value="some $i in $rows, $j in 1 to ($i - 1) satisfies
          $cols[$i]/m:cell[$j]/@u = $cols[$j]/m:cell[$i]/@u and m:cmp($cols[$i]/m:cell[$j]/@v,$cols[$j]/m:cell[$i]/@v) ne 0"/>
      <sch:let name="bounded" value="every $i in $rows, $j in $rows satisfies $i = $j or
          m:bound($cols[$i]/m:cell[$i],$cols[$j]/m:cell[$j],$cols[$i]/m:cell[$j])"/>
      <sch:let name="psd" value="if ($square and not($negative or $asymmetric) and $bounded)
          then m:psd($cols) else 'diagnosed'"/>
      <sch:assert id="COV-SQUARE" role="error" test="$square">Each column needs as many entries as the matrix has columns.</sch:assert>
      <sch:assert id="COV-DIMENSION" role="error" test="$n = $dimension">Covariance dimension disagrees with the coordinate count.</sch:assert>
      <sch:assert id="COV-DIAGONAL" role="error" test="not($negative)">A variance cannot be negative.</sch:assert>
      <sch:assert id="COV-SYMMETRY" role="error" test="not($asymmetric)">Mirrored covariance entries with equal units must agree.</sch:assert>
      <sch:assert id="COV-BOUND" role="error" test="$bounded">Squared covariance exceeds the product of its variances.</sch:assert>
      <sch:assert id="COV-PSD" role="error" test="$psd ne 'invalid'">The covariance matrix must be positive semidefinite.</sch:assert>
      <sch:report id="COV-PSD-UNKNOWN" role="warning" test="$psd = 'unknown'">Cannot establish positive semidefiniteness with missing values, incompatible units or excessive decimal scaling.</sch:report>
    </sch:rule>
    <sch:rule context="si:measurementUncertaintyMultivariateXMLList/si:ellipsoidalRegionMUXMLList | si:measurementUncertaintyMultivariateXMLList/si:rectangularRegionMUXMLList">
      <sch:assert id="REGION-PARAMETERS" role="error"
          test="every $p in (si:coverageFactorXMLList,si:coverageProbabilityXMLList,si:distributionXMLList,si:degreesOfFreedomXMLList) satisfies count(m:tokens($p)) = 1">Provide each coverage parameter once for the joint region.</sch:assert>
    </sch:rule>
  </sch:pattern>

  <sch:pattern id="hybrid-quantities">
    <sch:rule context="si:hybrid[si:real or si:constant]">
      <sch:let name="items" value="si:real | si:constant"/>
      <sch:let name="known" value="$items[m:base(si:unit) ne '']"/>
      <sch:let name="bases" value="distinct-values(for $item in $known return m:base($item/si:unit))"/>
      <sch:let name="finite" value="$known[not(normalize-space(si:value) = 'NaN')]"/>
      <sch:assert id="HYBRID-SI" role="error" test="exists($items/si:unit[starts-with(.,'\')])">Include a machine-readable SI representation.</sch:assert>
      <sch:assert id="HYBRID-UNITS" role="error" test="count(distinct-values($items/si:unit)) = count($items)">Use distinct units for alternative representations.</sch:assert>
      <sch:assert id="HYBRID-DIMENSION" role="error" test="count($bases) le 1">Recognized scalar units have incompatible dimensions.</sch:assert>
      <sch:report id="HYBRID-VALUE" role="warning" test="count($bases) = 1 and (some $item in $finite[position() gt 1] satisfies
            m:compare(m:scaled($finite[1]),m:scaled($item)) ne 0)">SI prefix conversion gives different values. Check rounding.</sch:report>
    </sch:rule>
    <sch:rule context="si:hybrid[si:realListXMLList or si:realList]">
      <sch:assert id="HYBRID-COUNT" role="error"
          test="count(distinct-values(for $list in (si:realList | si:realListXMLList) return count($list/si:real) + count(m:tokens($list/si:valueXMLList)))) = 1">Alternative real lists need the same reading count.</sch:assert>
    </sch:rule>
  </sch:pattern>
</sch:schema>
