# mCBOR-DCC Format Specification (v1)

[Documentation](README.md) · [Project overview](../README.md)

- [1. Design Goals & Normative Invariants](#1-design-goals--normative-invariants)
- [2. Top-Level Framing & Media Type](#2-top-level-framing--media-type)
- [3. Primitive & D-SI v2.3.0 Encodings](#3-primitive--d-si-v230-encodings)
- [4. DCC v3.4.0 / v4 Domain Map Schemas](#4-dcc-v340--v4-domain-map-schemas)
- [5. Canonical DCC-XML Profile & XMLDSig Transport](#5-canonical-dcc-xml-profile--xmldsig-transport)
- [6. Native mCBOR Multi-Signatures (`COSE_Sign`, CBOR Tag `98`)](#6-native-mcbor-multi-signatures-cose_sign-cbor-tag-98)
- [7. Wire-Size & Throughput Comparison (`DCC-XML` vs `mCBOR-DCC v1`)](#7-wire-size--throughput-comparison-dcc-xml-vs-mcbor-dcc-v1)

Deterministic binary **Metrological CBOR** representation of **PTB Digital Calibration Certificates** (`DCC v3.4.0` / `v3.4.0-rc.4` and forward-compatible `v4.x`, paired with `D-SI v2.3.0`), implemented symmetrically in [`DCC.NET`](https://github.com/Vanaheimr/DCC.NET) and [`DCC.TS`](https://github.com/Vanaheimr/DCC.TS) (`@vanaheimr/dcc`).

---

The [Rust codec](../libs/DCC.RS/src/model/mcbor) implements the payload
and XMLDSig transport in sections 1–5 for **3.4.0-rc.4**. It uses
[MetrologicalCBOR.RS](https://github.com/Vanaheimr/MetrologicalCBOR.RS)
for deterministic CBOR. Section 6 covers the separate COSE envelope,
currently exercised by DCC.NET and DCC.TS. See the [exchange tests](implementations.md#complete-mcbor-dcc-payloads).

## 1. Design Goals & Normative Invariants

1. **Domain round trips.** Preserve the fields of the supported DCC model. Canonical XML can expand or collapse shared D-SI columns. The [conformance suite](xml.md#d-si-uncertainty-round-trips) compares the original fields independently and checks byte identity on binary re-encoding for its corpus.
2. **RFC 8949 Core Deterministic CBOR with Descriptive Text Keys:**
   - All CBOR maps use camelCase UTF-8 text keys matching the PTB XSD vocabulary.
   - Encoders MUST enforce RFC 8949 §4.2.1 deterministic encoding (length-first bytewise-lexicographic encoded key order, shortest integer/bignum/float widths, canonical quiet `NaN` `0xf97e00`, no indefinite-length items, no duplicate map keys).
   - Decoders MUST reject non-deterministic CBOR inputs (`CBORReaderOptions.Canonical` / `decode(..., { strict: true })`).
   - Because map keys are descriptive text strings and scalar readings use CBOR Tag `44252`, `CBORJSON` (`mcborToJson` / `CBORJSON.ToJSON`) automatically yields a human-readable JSON representation (`mJSON-DCC`).
3. **First-Class CBOR Tag `44252` (`0xACDC`) Metrology:** Standard D-SI `<si:real>` measurements encode directly as IANA CBOR Tag `44252` (`MetrologicalValue`), preserving exact decimal scale (`800.00` != `800.0`) and SI prefixes (`22.50 kW` != `22500 W`).
4. **Normative Canonical Signature Rule (Zero Sidecar Bloat, Zero Split-Brain Surface):**
   - **mCBOR Signatures (`COSE_Sign`, CBOR Tag `98`)** are ALWAYS computed and verified over the deterministic unsigned `mCBOR-DCC` payload bytes (with descriptive text keys).
   - **Transported XMLDSig Signatures (`"xmlSignatures"`)** are ALWAYS defined over the **Canonical DCC-XML Profile** (§5). Reconstructing XML from the mCBOR domain model reproduces the exact `exc-c14n` payload bytes with **0 bytes of raw XML payload duplication**, eliminating Dual-View / Split-Brain attacks by construction.

---

## 2. Top-Level Framing & Media Type

- **Media Type:** `application/vnd.ptb.dcc+cbor`
- **Unsigned mCBOR-DCC Document:**
  Wrapped in IANA Self-Described CBOR **Tag `55799`** (`0xd9d9f7`) containing the root certificate map:
  ```cddl
  UnsignedMcborDcc = #6.55799(DccRootMap)
  ```
- **Signed mCBOR-DCC Document (1..N Signatures):**
  Wrapped in RFC 9052 **`COSE_Sign` (Tag `98`)** (optionally preceded by Tag `55799`):
  ```cddl
  SignedMcborDcc = #6.98([
      protected   : bstr .cbor { 3 : "application/vnd.ptb.dcc+cbor" },
      unprotected : {},
      payload     : bstr, ; exact deterministic bytes of UnsignedMcborDcc (#6.55799(DccRootMap))
      signatures  : [ + CoseSignature ]
  ])
  ```
- **Auto-Detection (`ParseAuto`):**
  - Leading bytes `0xD9 0xD9 0xF7` (Tag `55799`) or `0xD8 0x62` (Tag `98`) -> binary `mCBOR-DCC`.
  - Leading `<` (`0x3C`, after optional UTF-8 whitespace/BOM) -> `DCC-XML`.

---

## 3. Primitive & D-SI v2.3.0 Encodings

### 3.1 Exact Decimals & IEEE Non-Finite Tokens (`DsiNumber`)
- **Integer scale (`exponent == 0`, e.g. `"0"`, `"2"`, `"-100"`):** CBOR Major Type 0/1 integer (or Tag `2`/`3` bignum beyond 64 bits).
- **Fractional or scientific scale (`exponent != 0`, e.g. `"800.00"` -> `[-2, 80000]`, `"5e2"` -> `[2, 5]`):** RFC 8949 **Tag `4`** decimal fraction `#6.4([exponent: int, mantissa: int / bignum])`.
- **Special IEEE values (only where D-SI XSD permits `NaN` or `INF`, i.e. `coverageProbability`, `degreesOfFreedom`, `correlations`):** canonical deterministic CBOR Half-Float (`NaN` = `0xf97e00`, `+INF` = `0xf97c00`).

**Negative zero takes precedence over the integer and fraction rules.** An
integer mantissa cannot distinguish the two signs of zero. In signed D-SI
decimal fields encode negative zero as a CBOR text string (major type 3).
Use exactly `-0` for scale zero or `-0.` followed by 1–28 ASCII zeros for the
corresponding fractional scale. For example, `-0.000` encodes as
`66 2d 30 2e 30 30 30`. A non-negative decimal exponent yields scale zero.
Preserve the sign in XML even though the two zeros compare numerically equal.

Reject all other finite decimal text, including whitespace, extra leading
zeros, exponent notation, positive zero and nonzero values. This rule does
not extend the XML lexical space of unsigned fields such as `valueStandardMU`.
Tag 4, tag 44252 and all previously representable numbers keep their encodings.
Older readers may reject the new text form.

### 3.2 Reference & Index Attributes
Optional XML attributes on DCC elements are inlined directly into the element's CBOR map **only when present / non-empty** (empty arrays and `null`/`undefined` fields are ALWAYS omitted):
- `"id": tstr` (`@id`)
- `"refId": [+ tstr]` (`@refId`)
- `"refType": [+ tstr]` (`@refType`)
- `"index": uint` (`@index`)
- `"listDimension": uint` (`@listDimension`)

### 3.3 Attributed List Containers
Where `dcc.xsd` permits `referenceAttributeGroup` on a list container (`measurands`, `uncertainties`, `informationSources`, `measurandSpecifications`, `parameters`, `domain`, `codomain`):
- If no `@id`, `@refId`, or `@refType` is present on the container: encoded directly as a CBOR array `[+ Item]`.
- If at least one attribute is present: encoded as `{ "items": [+ Item], ? "id": tstr, ? "refId": [+ tstr], ? "refType": [+ tstr] }`.

### 3.4 Arbitrary Foreign XML AST (`XmlAstNode`)
Used for `<dcc:comment>` children, `<dcc:xml>`, and `<dcc:mathml>`:
```cddl
XmlAstNode = {
    "name"     : tstr,                       ; localName
    ? "ns"     : tstr,                       ; namespaceURI (omitted if empty)
    ? "prefix" : tstr,                       ; prefix (omitted if empty)
    ? "nsDecls": { + tstr => tstr },         ; prefix ("" for xmlns) => namespaceURI
    ? "attrs"  : [ + XmlAstAttr ],           ; ordered/canonical attributes
    ? "children": [ + XmlAstChild ]
}
XmlAstAttr  = { "name": tstr, "value": tstr, ? "ns": tstr, ? "prefix": tstr }
XmlAstChild = XmlAstNode                     ; map = child element
            / tstr                           ; plain text node
            / { "cdata": tstr }              ; CDATA section
            / { "comment": tstr }            ; XML comment
```

The certificate root already binds `dcc`, `si` and `xml`. An XML subtree
using an inherited binding carries the prefix on its nodes without a new
`nsDecls` entry. Preserve explicit local declarations, including a default
namespace. See [the embedded D-SI example](../vectors/golden/dcc-custom-xml/input.xml).

### 3.5 D-SI v2.3.0 Quantities (`DsiQuantity`)
1. **`si:real` — Direct CBOR Tag `44252` Form (Default):**
   Encoded directly as naked `#6.44252(...)` (`MetrologicalValue`) whenever:
   - No extra D-SI metadata (`uniqueId`, `label`, `quantityKind`, `unitPid`, `significantDigit`, `dateTime`) is present, AND
   - `TryToMetrologicalValue(allowStandardUncertaintyFallback: false)` succeeds, AND
   - `DSIReal.FromMetrologicalValue(mv)` reproduces the **exact** decimal mantissa & exponent, the **exact** `unit.text` spelling, and the **exact** uncertainty (including exact decimal scale of `valueStandardMU` / `valueExpandedMU` / `coverageFactor`, exact `coverageProbability`, exact `distribution` spelling, exact `degreesOfFreedom`, and no `distrParameter1`/`distrParameter2`/`correlations`).
   - The reading has no negative zero. A tag-only encoder must fail if it would lose the sign.
2. **`si:real` — Extended Map Form (Fallback for negative zero, metadata or non-bijective unit/uncertainty):**
   For example, `{"dsi":"real","unit":"\\volt","value":"-0.00"}` preserves both the sign and scale.
   The same decimal rule applies to nested values such as list entries and constants.
   ```cddl
   DsiRealMap = {
       "dsi"               : "real",
       "value"             : DsiNumber,
       "unit"              : tstr,
       ? "uniqueId"        : tstr,
       ? "label"           : tstr,
       ? "quantityKind"    : DsiPid,
       ? "unitPid"         : DsiPid,
       ? "significantDigit": int,
       ? "dateTime"        : tstr,
       ? "uncertainty"     : DsiUnivariateUnc
   }
   DsiPid = { "framework": "SIDF" / "QUDT", "pid": tstr }
   ```
   *(Note: inside `<si:realList>` where a child `<si:real>` inherits `listUnit`, `"unit"` on the child is always populated with its effective unit; the `<si:realList>` encoder suppresses redundant child `<si:unit>` elements that match `listUnit`.)*
3. **`si:realInterval`:**
   `{ "dsi": "realInterval", "lower": DsiNumber, "lowerInclusive": bool, "upper": DsiNumber, "upperInclusive": bool, "unit": tstr, ? "label": tstr, ? "quantityKind": DsiPid, ? "unitPid": DsiPid, ? "dateTime": tstr }`
4. **`si:constant`:**
   `{ "dsi": "constant", "value": DsiNumber, "unit": tstr, ? "uniqueId": tstr, ? "label": tstr, ? "quantityKind": DsiPid, ? "unitPid": DsiPid, ? "significantDigit": int, ? "dateTime": tstr, ? "valueStandardMU": DsiNumber, ? "distribution": tstr, ? "distributionParameter1": DsiNumber, ? "distributionParameter2": DsiNumber, ? "degreesOfFreedom": DsiNumber, ? "correlations": DsiCorrelations }`
5. **`si:complex`:**
   `{ "dsi": "complex", "form": "cartesian" / "polar", "first": DsiNumber, "second": DsiNumber, "unit": tstr, ? "unitPhase": tstr, ? "componentUniqueIds": [tstr, tstr], ? "label": tstr, ? "quantityKind": DsiPid, ? "unitPid": DsiPid, ? "unitPhasePid": DsiPid, ? "dateTime": tstr, ? "bivariateUncertainty": DsiMultiUnc }`
6. **`si:hybrid`:**
   `{ "dsi": "hybrid", "representations": [ + DsiQuantity ] }`
7. **D-SI Lists (`si:realList`, `si:realListXMLList`, `si:realIntervalXMLList`, `si:complexList`, `si:complexListXMLList`, `si:list`):**
   - `si:realList`: `{ "dsi": "realList", "items": [ + (#6.44252 / DsiRealMap) ], ? "label": tstr, ? "dateTime": tstr, ? "listQuantityKind": DsiPid, ? "listUnit": tstr, ? "listUnitPid": DsiPid, ? "listSignificantDigit": int, ? "listUnivariateUncertainty": DsiUnivariateUnc, ? "multivariateUncertainty": DsiMultiUnc }`
   - `si:realListXMLList`: `{ "dsi": "realListXMLList", "values": [ + DsiNumber ], "units": [ + tstr ], ? "uniqueIds": [ + tstr ], ? "labels": [ + tstr ], ? "quantityKinds": [ + DsiPid ], ? "unitPids": [ + DsiPid ], ? "significantDigits": [ + int ], ? "dateTimes": [ + tstr ], ? "univariateUncertainties": [ + DsiUnivariateUnc ], ? "multivariateUncertainty": DsiMultiUnc }`
   - `si:realIntervalXMLList`: `{ "dsi": "realIntervalXMLList", "lowerBounds": [ + DsiNumber ], "upperBounds": [ + DsiNumber ], "lowerBoundsInclusive": bool, "upperBoundsInclusive": bool, "units": [ + tstr ], ? "labels": [ + tstr ], ? "unitPids": [ + DsiPid ], ? "quantityKinds": [ + DsiPid ], ? "dateTimes": [ + tstr ] }`
   - `si:complexList`: `{ "dsi": "complexList", "items": [ + DsiComplex ], ? "label": tstr, ? "dateTime": tstr, ? "listQuantityKind": DsiPid, ? "listUnit": tstr, ? "listUnitPhase": tstr, ? "listUnitPid": DsiPid, ? "listUnitPhasePid": DsiPid, ? "listBivariateUncertainty": DsiMultiUnc, ? "multivariateUncertainty": DsiMultiUnc }`
   - `si:complexListXMLList`: `{ "dsi": "complexListXMLList", "form": "cartesian" / "polar", "firstComponents": [ + DsiNumber ], "secondComponents": [ + DsiNumber ], "units": [ + tstr ], ? "phaseUnits": [ + tstr ], ? "labels": [ + tstr ], ? "quantityKinds": [ + DsiPid ], ? "unitPids": [ + DsiPid ], ? "phaseUnitPids": [ + DsiPid ], ? "dateTimes": [ + tstr ], ? "bivariateUncertainty": DsiMultiUnc, ? "multivariateUncertainty": DsiMultiUnc }`
   - `si:list`: `{ "dsi": "list", "children": [ + DsiListMember ], ? "label": tstr, ? "dateTime": tstr }`
8. **D-SI Uncertainties (`DsiUnivariateUnc`, `DsiMultiUnc`):**
   - `standardMU`: `{ "kind": "standardMU", "valueStandardMU": DsiNumber, ? "distribution": tstr, ? "distributionParameter1": DsiNumber, ? "distributionParameter2": DsiNumber, ? "degreesOfFreedom": DsiNumber, ? "correlations": DsiCorrelations }`
   - `expandedMU`: `{ "kind": "expandedMU", "valueExpandedMU": DsiNumber, "coverageFactor": DsiNumber, ? "coverageProbability": DsiNumber, ? "distribution": tstr, ? "distributionParameter1": DsiNumber, ? "distributionParameter2": DsiNumber, ? "degreesOfFreedom": DsiNumber, ? "correlations": DsiCorrelations }`
   - `coverageIntervalMU`: `{ "kind": "coverageIntervalMU", "valueStandardMU": DsiNumber, "intervalMin": DsiNumber, "intervalMax": DsiNumber, ? "coverageProbability": DsiNumber, ? "distribution": tstr, ? "distributionParameter1": DsiNumber, ? "distributionParameter2": DsiNumber, ? "degreesOfFreedom": DsiNumber, ? "correlations": DsiCorrelations }`
   - `expandedUnc` and `coverageInterval` preserve the deprecated D-SI XML choices for scalars and list entries. Use the fields of `expandedMU` and `coverageIntervalMU` respectively, with the legacy name as `kind`. The XML magnitudes `uncertainty` and `standardUnc` map to `valueExpandedMU` and `valueStandardMU`. Omit distribution parameters, degrees of freedom and correlations. Older decoders reject these two new kinds. Existing modern kinds retain their encoding.
   - For `realListXMLList` each uncertainty column has either one token or as many tokens as the readings. If any column varies by row, encode one uncertainty map per row, repeating shared values. A single shared map suffices when every input column has one token.
   - `dependenciesMU`: `{ "kind": "dependenciesMU", "inputQuantityIds": [ + tstr ], "valueContributionsMU": [ + DsiNumber ], ? "valueStandardMU": DsiNumber, ? "labels": [ + tstr ], ? "effectiveDegreesOfFreedom": DsiNumber }`
   - `DsiCorrelations`: `{ "values": [ + DsiNumber ], "correlatedQuantityIds": [ + tstr ] }`
   - `regionMU`: `{ "kind": "regionMU", "regionKind": "ellipsoidal" / "rectangular", "covarianceMatrix": [ + [ + { "value": DsiNumber, "unit": tstr } ] ], "coverageFactor": DsiNumber, ? "coverageProbability": DsiNumber, ? "distribution": tstr, ? "degreesOfFreedom": DsiNumber }`
   - `multiDependenciesMU`: `{ "kind": "multiDependenciesMU", "dependencies": [ + DsiDependenciesMU ] }`

**Historic D-SI forms.** The following additional encodings preserve source
choices from SI_Format.xsd 2.3.0. Modern documents retain their previous bytes.

- A constant can additionally carry `"uncertainty": DsiNumber`. Preserve
  `valueStandardMU` independently. Prefer the latter for conversion when both
  are present.
- In a real-list row, the historic key `measurementUncertaintyUnivaraite`
  replaces `uncertainty` for the misspelled XML wrapper. A real list can
  similarly use `listsignificantDigit` in place of `listSignificantDigit`
  and `listUnivariateUnc` in place of `listUnivariateUncertainty`. Each
  alternative keeps the normal value type. Reject competing keys for a field.
- `legacyRegion` as the `kind` of a region uses the same matrix and shape
  as `regionMU` and omits `degreesOfFreedom`. The owner determines direct,
  shared (`listBivariateUnc`) or `*RegionXMLList` placement. In the last
  case the matrix and coverage fields use the scalar XML names.
- A present but empty `listBivariateUnc` is legal. A complex list carries
  `"emptyListBivariateUnc": true` only in this case, excluding a simultaneous
  `listBivariateUncertainty`. An absent wrapper has neither field.


---

## 4. DCC v3.4.0 / v4 Domain Map Schemas

### 4.1 Root Certificate Map (`DccRootMap`)
```cddl
DccRootMap = {
    "format"            : "mCBOR-DCC",
    "formatVersion"     : 1,
    "schemaVersion"     : tstr,                      ; e.g. "3.4.0-rc.4"
    ? "schemaLocation"  : tstr,                      ; preserved @xsi:schemaLocation when present
    ? "reportTitle"     : DccText,
    "administrativeData": DccAdministrativeData,
    "measurementResults": DccMeasurementResultList,
    ? "comment"         : [ * XmlAstNode ],          ; present if <dcc:comment> exists
    ? "document"        : DccByteData,
    ? "xmlSignatures"   : [ + tstr ]                 ; verbatim <Signature> XML blocks (see §5)
}
```

### 4.2 Common DCC Types
- **`DccText`:**
  - Compact form when `contents.length == 1` and neither `DCCText` nor `DCCStringWithLang` carries `lang`, `id`, `refId`, or `refType`: plain `tstr`? **NO** — always encode consistently as `{ "contents": [ + DccLocalizedString ], ? "id": tstr, ? "refId": [ + tstr ] }` where `DccLocalizedString = { "value": tstr, ? "lang": tstr, ? "id": tstr, ? "refId": [ + tstr ], ? "refType": [ + tstr ] }` so JSON consumers have a uniform schema without type ambiguity.
- **`DccByteData`:**
  `{ "fileName": tstr, "mimeType": tstr, "data": bstr, ? "name": DccText, ? "description": DccRichContent, ? "id": ..., ? "refId": ..., ? "refType": ... }` *(raw binary `bstr` in CBOR — 25 % smaller than Base64 XML!)*.
- **`DccCustomXml`:**
  `{ ? "element": XmlAstNode, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccRichContent`:**
  `{ "items": [ * DccRichContentItem ], ? "name": DccText, ? "id": ..., ? "refId": ..., ? "refType": ... }` where `DccRichContentItem` is `{ "kind": "content", "content": DccLocalizedString }`, `{ "kind": "file", "file": DccByteData }`, or `{ "kind": "formula", "formula": DccFormula }`.
- **`DccLocation`:**
  `{ "fields": [ + DccLocationField ] }` where `DccLocationField` is `{ "kind": "city" / "countryCode" / "postCode" / "postOfficeBox" / "state" / "street" / "streetNo", "value": tstr }`, `{ "kind": "further", "further": DccRichContent }`, or `{ "kind": "positionCoordinates", "positionCoordinates": DccPositionCoordinates }`.
- **`DccPositionCoordinates`:**
  `{ "positionCoordinateSystem": tstr, "positionCoordinate1": (#6.44252 / DsiRealMap), "positionCoordinate2": (#6.44252 / DsiRealMap), ? "positionCoordinate3": (#6.44252 / DsiRealMap), ? "reference": tstr, ? "declaration": DccRichContent, ? "link": tstr, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccContact` / `DccContactNotStrict`:**
  `{ "name": DccText, ? "eMail": tstr, ? "phone": tstr, ? "fax": tstr, ? "link": tstr, ? "location": DccLocation, ? "descriptionData": DccByteData, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccSoftware`:**
  `{ "name": DccText, "release": tstr, ? "type": tstr, ? "description": DccRichContent, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccIdentification`:**
  `{ "issuer": tstr, "value": tstr, ? "name": DccText, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccEquipmentClass`:**
  `{ "reference": tstr, "classID": tstr, ? "link": tstr, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccHash`:**
  `{ "referral": DccText, "referralID": tstr, "procedure": tstr, "value": tstr, ? "description": DccRichContent, ? "inValidityRange": bool, ? "traceable": bool, ? "linkedReport": DccHash, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccRefList`:**
  `{ "refs": [ + (? tstr) ], ? "name": DccText, ? "description": DccRichContent, ? "id": tstr, ? "refType": [ + tstr ], ? "index": uint }` *(where missing `@refId` on `<dcc:ref/>` is CBOR `null`)*.
- **`DccQuantityValue`:**
  - D-SI quantity/list: `#6.44252` or `DsiQuantityMap`
  - `<dcc:noQuantity>`: `{ "kind": "noQuantity", "content": DccRichContent }`
  - `<dcc:charsXMLList>`: `{ "kind": "charsXMLList", "values": [ * tstr ] }`
- **`DccPrimitiveQuantity`:**
  `{ "value": DccQuantityValue, ? "name": DccText, ? "description": DccRichContent, ? "index": uint, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccVariable`:**
  `{ "domain": ({ "kind": "unit", "unit": tstr } / { "kind": "domain", "quantities": AttributedList<DccPrimitiveQuantity> }), ? "name": DccText, ? "description": DccRichContent, ? "inputQuantityRefList": DccRefList, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccFormula`:**
  `{ "expression": ({ "kind": "latex", "latex": tstr } / { "kind": "mathml", "mathml": DccCustomXml }), ? "parameters": AttributedList<DccPrimitiveQuantity>, ? "variables": [ + DccVariable ], ? "codomain": ({ "kind": "unit", "unit": tstr } / { "kind": "codomain", "quantities": AttributedList<DccPrimitiveQuantity> }), ? "id": ..., ? "refId": ..., ? "refType": ... }`

### 4.3 Administrative Data (`DccAdministrativeData`)
- **`DccAdministrativeData`:**
  `{ "dccSoftware": [ + DccSoftware ], ? "refTypeDefinitions": [ + DccRefTypeDefinition ], "coreData": DccCoreData, "items": DccItemList, "calibrationLaboratory": DccCalibrationLaboratory, "respPersons": [ + DccRespPerson ], "customer": DccContact, ? "statements": [ + DccStatementMetaData ] }`
- **`DccRefTypeDefinition`:**
  `{ "name": DccText, "namespace": tstr, "link": tstr, ? "description": DccRichContent, ? "release": tstr, ? "value": tstr, ? "procedure": tstr, ? "refType": [ + tstr ] }`
- **`DccCoreData`:**
  `{ "countryCodeISO3166_1": tstr, "usedLangCodeISO639_1": [ + tstr ], "mandatoryLangCodeISO639_1": [ + tstr ], "uniqueIdentifier": tstr, ? "identifications": [ + DccIdentification ], ? "receiptDate": tstr, "beginPerformanceDate": tstr, "endPerformanceDate": tstr, "performanceLocation": { "value": tstr, ? "id": ..., ? "refId": ..., ? "refType": ... }, ? "issueDate": tstr, ? "reportAmendedSubstituted": { "typeOfChange": tstr, "replacedUniqueIdentifier": tstr, ? "id": ..., ? "refId": ..., ? "refType": ... }, ? "previousReport": DccHash }`
- **`DccItemList`:**
  `{ "items": [ + DccItem ], ? "name": DccText, ? "equipmentClasses": [ + DccEquipmentClass ], ? "description": DccRichContent, ? "owner": DccContact, ? "manufacturer": DccContactNotStrict, ? "identifications": [ + DccIdentification ], ? "id": tstr, ? "refId": [ + tstr ] }`
- **`DccItem`:**
  `{ "name": DccText, ? "equipmentClasses": [ + DccEquipmentClass ], ? "description": DccRichContent, ? "owner": DccContact, ? "installedSoftwares": [ + DccSoftware ], ? "manufacturer": DccContactNotStrict, ? "model": tstr, "identifications": [ + DccIdentification ], ? "itemQuantities": [ + DccInstrumentQuantity ], ? "subItems": DccItemList, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccCalibrationLaboratory`:**
  `{ "contact": DccContact, ? "calibrationLaboratoryCode": tstr, ? "cryptElectronicSeal": bool, ? "cryptElectronicSignature": bool, ? "cryptElectronicTimeStamp": bool }`
- **`DccRespPerson`:**
  `{ "person": DccContactNotStrict, ? "description": DccRichContent, ? "role": tstr, ? "mainSigner": bool, ? "cryptElectronicSeal": bool, ? "cryptElectronicSignature": bool, ? "cryptElectronicTimeStamp": bool, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccStatementMetaData`:**
  `{ ? "name": DccText, ? "description": DccRichContent, ? "countryCodesISO3166": [ + tstr ], ? "convention": tstr, ? "traceable": bool, ? "norms": [ + tstr ], ? "references": [ + tstr ], ? "links": [ + tstr ], ? "declaration": DccRichContent, ? "valid": bool, ? "validXMLList": [ + bool ], ? "date": tstr, ? "period": tstr, ? "respAuthority": DccContact, ? "conformity": tstr, ? "conformityXMLList": [ + tstr ], ? "data": DccData, ? "nonSIDefinition": tstr, ? "nonSIUnit": tstr, ? "location": DccLocation, ? "id": ..., ? "refId": ..., ? "refType": ... }`

### 4.4 Measurement Results (`DccMeasurementResultList`)
- **`DccInstrumentQuantity`:**
  `{ "value": DccQuantityValue, ? "name": DccText, ? "description": DccRichContent, ? "metaDataList": [ + DccStatementMetaData ], ? "index": uint, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccInformationSource`:**
  `{ "reference": tstr, ? "referenceID": tstr, ? "link": tstr, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccMeasurandSpecification`:**
  `{ "name": DccText, ? "description": DccRichContent, ? "informationSources": AttributedList<DccInformationSource>, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccMeasurand`:**
  `{ "name": DccText, ? "description": DccRichContent, ? "informationSources": AttributedList<DccInformationSource>, ? "measurandSpecifications": AttributedList<DccMeasurandSpecification>, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccUsedMethod`:**
  `{ "name": DccText, ? "description": DccRichContent, ? "norms": [ + tstr ], ? "references": [ + tstr ], ? "links": [ + tstr ], ? "usedMethodQuantities": [ + DccPrimitiveQuantity ], ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccMeasuringEquipment`:**
  `{ "name": DccText, ? "equipmentClasses": [ + DccEquipmentClass ], ? "description": DccRichContent, ? "certificate": DccHash, ? "manufacturer": DccContactNotStrict, ? "model": tstr, ? "identifications": [ + DccIdentification ], ? "measuringEquipmentQuantities": [ + DccInstrumentQuantity ], ? "installedSoftware": [ + DccSoftware ], ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccMeasuringEquipmentList`:**
  `{ "items": [ + DccMeasuringEquipment ], ? "name": DccText, ? "equipmentClasses": [ + DccEquipmentClass ], ? "description": DccRichContent, ? "owner": DccContact, ? "identifications": [ + DccIdentification ] }`
- **`DccInfluenceCondition`:**
  `{ "name": DccText, ? "description": DccRichContent, ? "status": tstr, ? "certificate": DccHash, ? "data": DccData, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccRelativeUncertainty`:**
  `{ "mode": "single" / "xmlList", "values": [ + DsiNumber ], "units": [ + tstr ], ? "coverageFactors": [ + DsiNumber ], ? "coverageProbabilities": [ + DsiNumber ], ? "distributions": [ + tstr ], ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccFormulaUncertainty`:**
  `{ "formula": DccFormula, ? "coverageFactor": DsiNumber, ? "coverageProbability": DsiNumber, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccUncertainty`:**
  `{ "content": ({ "kind": "relativeUncertainty", "relativeUncertainty": DccRelativeUncertainty } / { "kind": "formulaUncertainty", "formulaUncertainty": DccFormulaUncertainty }), ? "name": DccText, ? "description": DccRichContent, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccRelativeUncertaintyDeprecated`:**
  `{ "kind": "single", "real": (#6.44252 / DsiRealMap) }` or `{ "kind": "xmlList", "list": DsiRealListXmlList }`
- **`DccQuantity`:**
  `{ "value": DccQuantityValue, ? "name": DccText, ? "description": DccRichContent, ? "uncertainties": AttributedList<DccUncertainty>, ? "relativeUncertainty": DccRelativeUncertaintyDeprecated, ? "measurands": AttributedList<DccMeasurand>, ? "usedMethods": [ + DccUsedMethod ], ? "usedSoftware": [ + DccSoftware ], ? "measuringEquipments": DccMeasuringEquipmentList, ? "influenceConditions": [ + DccInfluenceCondition ], ? "measurementMetaData": [ + DccStatementMetaData ], ? "index": uint, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccList`:**
  `{ "items": [ + ({ "itemKind": "quantity", "quantity": DccQuantity } / { "itemKind": "list", "list": DccList } / { "itemKind": "refList", "refList": DccRefList }) ], ? "name": DccText, ? "description": DccRichContent, ? "dateTime": tstr, ? "dateTimeXMLList": [ + tstr ], ? "measurands": AttributedList<DccMeasurand>, ? "usedMethods": [ + DccUsedMethod ], ? "usedSoftware": [ + DccSoftware ], ? "measuringEquipments": DccMeasuringEquipmentList, ? "influenceConditions": [ + DccInfluenceCondition ], ? "measurementMetaData": [ + DccStatementMetaData ], ? "uncertainties": AttributedList<DccUncertainty>, ? "listDimension": uint, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccData`:**
  `{ "items": [ + ({ "itemKind": "text", "text": DccRichContent } / { "itemKind": "formula", "formula": DccFormula } / { "itemKind": "byteData", "byteData": DccByteData } / { "itemKind": "xml", "xml": DccCustomXml } / { "itemKind": "quantity", "quantity": DccQuantity } / { "itemKind": "list", "list": DccList }) ], ? "uncertainties": AttributedList<DccUncertainty>, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccResult`:**
  `{ "name": DccText, "data": DccData, ? "description": DccRichContent, ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccMeasurementResult`:**
  `{ "name": DccText, "results": [ + DccResult ], ? "description": DccRichContent, ? "measurands": AttributedList<DccMeasurand>, ? "usedMethods": [ + DccUsedMethod ], ? "usedSoftware": [ + DccSoftware ], ? "measuringEquipments": DccMeasuringEquipmentList, ? "influenceConditions": [ + DccInfluenceCondition ], ? "measurementMetaData": [ + DccStatementMetaData ], ? "id": ..., ? "refId": ..., ? "refType": ... }`
- **`DccMeasurementResultList`:**
  `{ "measurementResults": [ + DccMeasurementResult ], ? "measurands": AttributedList<DccMeasurand>, ? "usedMethods": [ + DccUsedMethod ], ? "usedSoftware": [ + DccSoftware ], ? "measuringEquipments": DccMeasuringEquipmentList, ? "influenceConditions": [ + DccInfluenceCondition ], ? "measurementMetaData": [ + DccStatementMetaData ] }`

---

## 5. Canonical DCC-XML Profile & XMLDSig Transport

To guarantee `Signed Canonical XML -> mCBOR-DCC -> Canonical XML` preserves all `1..N` W3C XMLDSig signatures with **0 bytes of duplicated payload**:

1. **Canonical DCC-XML Serialization (`ToCanonicalXmlString()` / `toCanonicalXmlString()`):**
   - UTF-8 without BOM, XML declaration `<?xml version="1.0" encoding="UTF-8"?>` immediately followed by `<dcc:digitalCalibrationCertificate` (no inter-element pretty-print whitespace anywhere).
   - Root attributes: `xmlns:dcc="https://ptb.de/dcc" xmlns:si="https://ptb.de/si"` (plus `xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="<schemaLocation>"` **only** when `schemaLocation` is set on the certificate) followed by `schemaVersion="<version>"`.
   - `administrativeData` children in canonical PTB order: `dccSoftware`, `refTypeDefinitions`, `coreData`, `items`, `calibrationLaboratory`, `respPersons`, `customer`, `statements`.
   - In the unsigned body, emit namespace declarations before regular attributes and use the compact empty-element spelling (`<dcc:ref refId="q1"/>`). Preserve the attribute order within each group. See the [byte fixtures](../vectors/golden/README.md) for foreign namespaces and references.
   - Verbatim `<Signature ...>` elements from `"xmlSignatures"` spliced immediately before `</dcc:digitalCalibrationCertificate>`.
2. **Canonical Enforcement on Conversion (`ToMcborBytes`):**
   - When encoding a `DigitalCalibrationCertificate` parsed from signed XML, the encoder verifies that the unsigned payload's Exclusive-C14N digest matches `ToCanonicalXmlString()`'s Exclusive-C14N digest.
   - If the original XML signature was computed over non-canonical XML (e.g. indented pretty-printing or reordered `xs:all` elements), `ToMcborBytes()` throws an explicit error unless the caller opts into `stripNonCanonicalXmlSignatures: true` (preventing silent transport of broken XML signatures).

---

## 6. Native mCBOR Multi-Signatures (`COSE_Sign`, CBOR Tag `98`)

### 6.1 Signature Computation (RFC 9052 §4.4)
Each `COSE_Signature` entry signs the deterministic CBOR encoding of:
```cddl
Sig_structure = [
    context        : "Signature",
    body_protected : bstr,   ; deterministic CBOR of { 3: "application/vnd.ptb.dcc+cbor" }
    sign_protected : bstr,   ; deterministic CBOR of { 1: algId, ? 4: kid, ? 33: x5chain, ? 34: x5t }
    external_aad   : h'',    ; empty byte string by default
    payload        : bstr    ; deterministic UnsignedMcborDcc (#6.55799(DccRootMap))
]
```

### 6.2 Algorithm Identifiers (`alg`, Protected Header Label `1`)

| Profile | COSE `alg` (`1`) | Signature Encoding | Family |
| --- | --- | --- | --- |
| `p256` | `-7` (`ES256`) | IEEE P1363 (`64` B) | Classical |
| `p384` | `-35` (`ES384`) | IEEE P1363 (`96` B) | Classical |
| `p521` | `-36` (`ES512`) | IEEE P1363 (`132` B) | Classical |
| `ed25519` / `ed448` | `-8` (`EdDSA`) | RFC 8032 (`64` / `114` B) | Classical |
| `rsa-sha256` / `384` / `512` | `-257` / `-258` / `-259` | PKCS#1 v1.5 | Classical |
| `sha256-rsa-MGF1` / `384` / `512` | `-37` / `-38` / `-39` | RSASSA-PSS (salt = hash len) | Classical |
| `ml-dsa-44` / `65` / `87` | `-48` / `-49` / `-50` (RFC 9964) | FIPS 204 pure ML-DSA | PostQuantum |
| `hash-ml-dsa-44/65/87-with-sha512` | `tstr` profile ID (e.g. `"hash-ml-dsa-65-with-sha512"`) | FIPS 204 HashML-DSA (SHA-512, empty context) | PostQuantum |
| `slh-dsa-*` (all 12 sets) | `tstr` profile ID (e.g. `"slh-dsa-sha2-128f"`) | FIPS 205 pure SLH-DSA | PostQuantum |
| `hash-slh-dsa-*` (all 12 RFC 9909 sets) | `tstr` profile ID (e.g. `"hash-slh-dsa-sha2-128f-with-sha256"`) | FIPS 205 HashSLH-DSA (empty context) | PostQuantum |
| `mldsa*` (all 18 RFC 10073 profiles) | `tstr` profile ID (e.g. `"mldsa65-ecdsa-p256-sha512"`)* | RFC 10073 composite signature | HybridComposite |

*\*Verifiers additionally accept provisional integer `-58` for `"mldsa44-ed25519-sha512"` for interoperability with `COSE.NET` and `@vanaheimr/cose`.*

### 6.3 Key Material Headers & Policies
- **Protected Header:** MUST contain `1: algId` (and optional `4: kid`). Placing `alg` in unprotected headers MUST be rejected.
- The protected signer header binds `33: x5chain` as a DER X.509 certificate `bstr` or a leaf-first array of DER byte strings. The signature covers the full ordered chain. The profile forbids X.509 for `hash-ml-dsa-*` per RFC 9881 §8.3.
- An unprotected `33: x5chain` requires a protected `34: x5t` matching the exact leaf DER using SHA-256, SHA-384 or SHA-512. This alternative leaves the issuers outside the binding. Reject duplicate chains, unprotected thumbprints, orphan thumbprints and certificate headers on the shared body. See [RFC 9360 §2](https://www.rfc-editor.org/rfc/rfc9360.html#section-2).
- An optional unprotected `"spki": bstr` carries a DER `SubjectPublicKeyInfo` and must match the leaf when present. Embedded key material never establishes trust on its own.
- **Verification Policies:** Identical to `DCCXmlSignature`: `RequireAllPresentValid`, `RequirePostQuantum`, and `RequireHybrid` (satisfied by either an atomic `HybridComposite` signature or a parallel co-signature combination of at least one `Classical` and at least one `PostQuantum` signature).

---

## 7. Wire-Size & Throughput Comparison (`DCC-XML` vs `mCBOR-DCC v1`)

Even with descriptive `camelCase` CBOR text keys (preserving direct `CBORJSON` / `mJSON-DCC` readability), lossless `mCBOR-DCC (v1)` achieves **61 % – 71 % smaller unsigned payloads** than formatted DCC-XML (**36 % – 53 % smaller** than minified single-line Canonical DCC-XML) and **5.1× smaller signature framing overhead** (`212 B` for P-256 `COSE_Sign` + embedded SPKI vs `1,091 B` for W3C XMLDSig):

| Certificate Vector | DCC-XML (UTF-8) | Canonical XML | Unsigned `mCBOR-DCC` | Savings vs XML | Signed XMLDSig (`P-256`) | Signed `COSE_Sign` (`P-256`) | Signed Savings |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `vectors/certificate.xml` | 2,690 B | 2,230 B | **1,043 B** | **−61.2 %** | 3,321 B | **1,255 B** | **−62.2 %** |
| `eichrecht_dc_hpc_charger` (4 rings + OCMF + PDF) | 32,044 B | 19,366 B | **11,920 B** | **−62.8 %** | 20,324 B | **12,132 B** | **−40.3 %** |
| `gp_ac_power_impedance_three_phase` | 17,309 B | 9,562 B | **5,484 B** | **−68.3 %** | 10,520 B | **5,696 B** | **−45.9 %** |
| `gp_mass_oiml_e1_weights` | 20,354 B | 11,833 B | **6,013 B** | **−70.5 %** | 12,791 B | **6,225 B** | **−51.3 %** |
| `gp_pressure_deadweight_balance` | 14,705 B | 8,849 B | **5,442 B** | **−63.0 %** | 9,807 B | **5,654 B** | **−42.3 %** |
| `gp_temperature_its90_prt` | 19,916 B | 11,198 B | **7,154 B** | **−64.1 %** | 12,156 B | **7,366 B** | **−39.4 %** |

- **Post-Quantum & Binary Attachments:** Because `COSE_Sign` and `DccByteData` carry raw binary `bstr` instead of Base64 text, large embedded PDF/CSV attachments (`<dcc:document>`, `<dcc:file>`, `<dcc:byteData>`) and 2.4–49.8 KB Post-Quantum signatures (`ML-DSA`, `CompositeMLDsa`, `SLH-DSA`) avoid the 33 % Base64 expansion entirely.
- **Validated Decode Throughput:** On the 32 KB four-ring `eichrecht_dc_hpc_charger` certificate in Node.js (`@vanaheimr/dcc`), strict deterministic `DigitalCalibrationCertificate.fromMcborBytes` completes in **~2.1 ms** vs **~5.2 ms** for offline XSD validation + XML parsing (**~2.5× faster**).
