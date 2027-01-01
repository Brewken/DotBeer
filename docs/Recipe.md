# Recipe

The information stored in a beer recipe.

<strong>Recipe</strong> is a JSON object with the following properties:

| Property | Required? | Type | Since | Description |
| -------- | --------- | ---- | ----- | ----------- |
| name | ✅ | string |  |  |
| recipe_type | ✅ | Enum:<br>&nbsp;∙ `cider`<br>&nbsp;∙ `kombucha`<br>&nbsp;∙ `soda`<br>&nbsp;∙ `other`<br>&nbsp;∙ `mead`<br>&nbsp;∙ `wine`<br>&nbsp;∙ `extract`<br>&nbsp;∙ `partial mash`<br>&nbsp;∙ `all grain` |  | The kind of beverage the recipe produces and, for beer, the mashing approach it uses. |
| author | ✅ | string |  | The person (or organisation) who wrote the recipe. |
| batch_size | ✅ | [Measurement::Volume](./Measurement.md#volume) |  | The volume into the fermentation vessel. |
| efficiency | ✅ | object |  | Stores each efficiency component. |
| efficiency.brewhouse | ✅ | [Measurement::PercentageSimple](./Measurement.md#percentagesimple) |  | The percentage of the grain's potential sugar that ends up in the fermenter.  This allows for everything lost on the way there (eg in the mash tun and the kettle).  It only applies to fermentables whose sugars have to be extracted (eg grain that is mashed or steeped).  The sugar in extracts, sugars, honey, fruit and juice is assumed to be fully available (though some of it will be lost with any wort left behind in the kettle).  So, in an extract recipe with no grain, this value has no effect. |
| ingredients | ✅ | object |  | All the recipe's ingredient additions.  Note that these lists are cross-references (via "local IDs") to ingredient definitions that must appear in the same file.  This saves on repetition when, eg, the same type of hop is added at more than one point.  If you are exporting one or more recipes, you must also export the full versions of their ingredients in the same file. |
| ingredients.fermentable_additions | ✅ | array of [FermentableRecipeAddition](#fermentablerecipeaddition) |  | All the fermentable additions to the recipe |
| ingredients.hop_additions |  | array of [HopRecipeAddition](#hoprecipeaddition) |  | All the hop additions to the recipe |
| ingredients.misc_additions |  | array of [MiscRecipeAddition](#miscrecipeaddition) |  | All the miscellaneous item additions to the recipe |
| ingredients.culture_additions |  | array of [CultureRecipeAddition](#culturerecipeaddition) |  | All the yeast and/or other culture additions to the recipe |
| folder_path |  | [DotBeer::FolderPath](./DotBeer.md#folderpath) |  | The suggested slash-delimited subfolder path in which to store this Recipe object. |
| coauthor |  | string |  | An additional author of the recipe. |
| created |  | [Measurement::DateOrDateTimeLocal](./Measurement.md#dateordatetimelocal) |  | When the recipe was created. |
| style_id |  | [DotBeer::LocalId](./DotBeer.md#localid) |  | Local ID of the style of this recipe.  (Obviously the style in question must be in the "styles" section of the same dotBeer file.) |
| equipment_id |  | [DotBeer::LocalId](./DotBeer.md#localid) |  | Local ID of the equipment for this recipe.  (Obviously the equipment in question must be in the "equipments" section of the same dotBeer file.) |
| water_base_id |  | [DotBeer::LocalId](./DotBeer.md#localid) |  | Optional parameter to specify the Local ID of the starting profile of the brewing water, which may be modified with salts etc to obtain the target profile. |
| water_target_id |  | [DotBeer::LocalId](./DotBeer.md#localid) |  | Optional parameter to specify the Local ID of the desired profile of the brewing water, which may be modified with salts etc from the base (starting) profile. |
| ro_water_mash |  | [Measurement::PercentageSimple](./Measurement.md#percentagesimple) |  | Percentage of the mash water that is reverse-osmosis (rather than the same profile as `water_base_id`).  If this field is not present, a value of 0.0 may be assumed. |
| ro_water_sparge |  | [Measurement::PercentageSimple](./Measurement.md#percentagesimple) |  | Percentage of the sparge water that is reverse-osmosis (rather than the same profile as `water_base_id`).  If this field is not present, a value of 0.0 may be assumed. |
| ro_water_top_up |  | [Measurement::PercentageSimple](./Measurement.md#percentagesimple) | 1.3.0 | Percentage of the top-up water (both `top_up_pre_boil` and `top_up_pre_fermentation`) that is reverse-osmosis (rather than the same profile as `water_base_id`).  If this field is not present, a value of 0.0 may be assumed. |
| target_mash_pH |  | [Measurement::Acidity](./Measurement.md#acidity) | 1.1.0 | The mash pH the brewer is aiming for, as measured on a sample cooled to room temperature, which is the convention for brewing pH targets.  (pH measured at mash temperature typically reads 0.2 to 0.3 lower.)  Software can use this to work out how much acid to add to the mash.  It is a property of the recipe, rather than of the mash, because the mash pH depends on the grain bill and the water, and a mash procedure can be shared between recipes.  Compare `start_pH` and `end_pH` in mash steps, which record (or set targets for) the pH of a particular step.  If this field is not present, there is no target. |
| top_up_pre_boil |  | [Measurement::Volume](./Measurement.md#volume) | 1.3.0 | Volume of water added after the mash (if any) and before the boil, usually in the kettle, to bring the wort up to the pre-boil volume (`pre_boil_size` in the boil procedure).  If absent, treat it as 0, unless the recipe does not have a mash.  In that case, all the water has to be added before the boil, so assume enough is added to give the pre-boil volume. |
| top_up_pre_fermentation |  | [Measurement::Volume](./Measurement.md#volume) | 1.3.0 | Volume of water added after the boil and before fermentation, usually in the fermentation vessel, to make up the batch size.  Eg this is how a "partial boil" works, where the kettle is too small to boil the whole batch.  It is included in `batch_size`.  If absent, treat it as 0. |
| water_treated_separately |  | boolean | 1.2.0 | How water agents (ie misc additions of miscs whose `misc_type` is `water agent` -- brewing salts and acids) are added to the brewing water, which determines which water each such addition goes into.<br /><br />If `false` (or absent), all the brewing water (mash and sparge) is treated together, eg in the hot liquor tank at the start of the brew day.  Each water agent addition then goes into all of the water, and its `schedule` should be `add_to_mash` with no `step`.  (Readers should treat any water agent addition with `stage` `add_to_mash` as going into all the water, whatever its `step`.)<br /><br />If `true`, each lot of water is treated separately, and the `schedule` of each water agent addition says which water it goes into:<ul><li>`add_to_mash` with no `step`: the mash water (ie the strike water and any other infusions)</li><li>`add_to_mash` with a `step` that is not a sparge step (ie whose `type` is not `sparge`): also the mash water.  (Software need not distinguish between different infusions.)</li><li>`add_to_mash` with a `step` that is a sparge step: the sparge water.  (Software need not distinguish between different sparge steps, eg where a batch sparge is done in two halves.)</li><li>`add_to_boil`: the kettle, eg for salts that only affect flavor, or for treating top-up water.</li></ul>A brewer who adds the same salt to both mash and sparge water therefore has two additions of it.<br /><br />Top-up water (`top_up_pre_boil` and `top_up_pre_fermentation`) is not part of the water that is treated together or separately, but it does count towards the final water profile.  If the recipe does not have a mash, all its water is top-up water, and the `schedule` of its water agent additions should be `add_to_boil`.<br /><br />Either way, all the water, including top-up water, ends up mixed together, so the final water profile (which is what should be compared with `water_target_id`) does not depend on this field.  What does depend on it is the mash pH, as only water agents in the mash water affect it.  In particular, acid added to the sparge water (eg to stop tannin extraction) does not affect the mash pH.<br /><br />NB: An addition's `step` refers to its mash step by position (see `step` in AdditionSchedule), so software that lets the user reorder, insert or delete mash steps should update the `step` of any water agent additions accordingly. |
| mash_id |  | [DotBeer::LocalId](./DotBeer.md#localid) |  | Local ID of the mash procedure used in this recipe.  (Obviously the mash in question must be in the "mashes" section of the same dotBeer file.) |
| boil_id |  | [DotBeer::LocalId](./DotBeer.md#localid) |  | Local ID of the boil procedure used in this recipe.  (Obviously the boil in question must be in the "boils" section of the same dotBeer file.) |
| fermentation_id |  | [DotBeer::LocalId](./DotBeer.md#localid) |  | Local ID of the fermentation procedure used in this recipe.  (Obviously the fermentation in question must be in the "fermentations" section of the same dotBeer file.) |
| notes |  | string |  |  |
| original_gravity |  | [Measurement::Gravity](./Measurement.md#gravity) |  | The expected gravity of wort when transferred to the fermenter.  Typically this and `final_gravity` are calculated values, so they are written out for information but ignored (or overwritten by a calculated value) for recipes read in from a file. |
| wort_clarity |  | [WortClarity](#wortclarity) | 1.1.0 | The expected clarity of the wort when it is transferred to the fermenter -- ie what the brewer anticipates, given the recipe, equipment and process (eg whether kettle finings are used, or whether the wort is whirlpooled).  If absent, `average` is assumed.  (What was actually seen on a given brewday goes in `measured_wort_clarity` in the brew log.)  See `WortClarity` for details. |
| final_gravity |  | [Measurement::Gravity](./Measurement.md#gravity) |  | The expected gravity of beer at the end of fermentation.  Comments about `original_gravity` apply equally here. |
| alcohol_by_volume |  | [Measurement::PercentageSimple](./Measurement.md#percentagesimple) |  | The expected alcohol by volume of the finished beer, typically calculated from `original_gravity` and `final_gravity`.  Comments about `original_gravity` apply equally here.  (Measured values for an actual brew of the recipe go in its brew log.) |
| ibu_estimate |  | [Measurement::Bitterness](./Measurement.md#bitterness) |  | Estimated bitterness of finished beer. |
| ibu_estimate_formula |  | Enum:<br>&nbsp;∙ `Tinseth`<br>&nbsp;∙ `Rager`<br>&nbsp;∙ `Noonan`<br>&nbsp;∙ `mIBU`<br>&nbsp;∙ `Garetz`<br>&nbsp;∙ `SMPH`<br>&nbsp;∙ `Daniels`<br>&nbsp;∙ `Mosher`<br>&nbsp;∙ `Burch`<br>&nbsp;∙ `other` |  | Used to differentiate which IBU formula is being used in a recipe. |
| color_estimate |  | [Measurement::Color](./Measurement.md#color) |  | The color of the finished beer, using SRM or EBC. |
| beer_pH |  | [Measurement::Acidity](./Measurement.md#acidity) |  | The final beer pH at the end of fermentation. |
| carbonation |  | [Measurement::Carbonation](./Measurement.md#carbonation) |  | The final carbonation of the beer when packaged or served. |
| aging |  | object | 1.3.0 | How the beer should be aged after it is packaged.  (Aging before packaging, eg lagering, is part of the fermentation procedure.) |
| aging.time |  | [Measurement::Time](./Measurement.md#time) |  | How long to age the beer. |
| aging.temperature |  | [Measurement::Temperature](./Measurement.md#temperature) |  | The temperature to age the beer at. |
| apparent_attenuation |  | [Measurement::PercentageNoMax](./Measurement.md#percentagenomax) |  | The total apparent attenuation of the finished beer after fermentation.  (This can be more than 100% if the final gravity is below 1.000 SG.) |
| taste |  | object |  | Subjective tasting notes, and rating. |
| taste.notes | ✅ | string |  |  |
| taste.rating | ✅ | `0.0 <= x <= 50.0` |  | Number between zero and 50 denoting the taste rating – corresponds to the 50 point BJCP rating system. |
| energy_content |  | [Measurement::EnergyPerVolume](./Measurement.md#energypervolume) |  | Estimate of the energy content of this beer (as used on nutritional labelling).  Typically calculated. |
| instructions |  | array of [Instruction](#instruction) |  | Records of individual instructions for this recipe |
| brew_logs |  | array of [BrewLog](#brewlog) |  | Records of individual brews of this recipe |


---

# Component Types

## AdditionSchedule

This object fully describes when, and for how long, a recipe addition should be made, with options for basis on time, gravity, or pH at any process step.

Hop additions that BeerXML would call *first wort* and *aroma* (eg whirlpool, hop stand or flameout additions) are expressed through the step of the boil in which they are made.  By convention, a boil has a pre-boil step (ramping up from mash temperature), then the boil proper, then one or more post-boil steps (eg whirlpool, hop stand, cooling).

Boil steps are classified by their temperatures and their order, as follows.  A boil step whose start or end temperature is not given is assumed to be at boiling at that point (and so no lower than any other temperature in the boil).<ul><li>The *boil proper* begins with the first step whose start and end temperatures are both at or above 81°C (178°F) and whose end temperature is not lower than its start temperature.  (81°C is above any mash-out temperature and below the boiling point of water at any inhabited altitude.)  It continues through each following step that also meets these conditions and whose start temperature is no lower than the end temperature of the step before it.</li><li>Any step before the boil proper is *pre-boil*.</li><li>The first step after the boil proper that does not meet the conditions above, and every step after it, is *post-boil*.</li></ul>Thus the boil proper ends as soon as the wort starts to cool, whether during a step or between steps.  Because temperatures are compared with each other rather than with 100°C, this works at any altitude: eg, after a boil at 95°C, a whirlpool held at 93°C is post-boil.  The length of the boil proper is the total `step_time` of its steps.

A step held at boiling after the boil (eg running a whirlpool pump before switching off the heat) is, by these rules, part of the boil proper, which is physically accurate, since hops in it behave as they would in the boil.  To have such a step treated as post-boil, give it a start temperature below the end temperature of the step before it.  So:<ul><li>a first wort addition is `add_to_boil` in a pre-boil step (typically `step` 1), with no `time` (because it is added at the start of that step -- see `time`)</li><li>an ordinary boil addition is `add_to_boil` in the boil proper (typically `step` 2, or with `step` not set), with `time` being how long before the end of the boil proper it is added</li><li>a whirlpool or hop stand addition is `add_to_boil` in a post-boil step (typically `step` 3).  As with any addition, if `time` is not set then the hops are added at the start of the step, so they steep for the step's `step_time`; and `duration` is only needed if they are removed before the end of the step</li></ul>Readers should classify steps by their temperatures and order, as above, rather than relying on the step numbers.

NB: For hop stand hop additions, if the hops are to be added (or should stop steeping) at a particular temperature, give the hop stand its own step, separate from any cooling or chilling steps, so that the start and end of that step mark when the hops go in and when they come out of the hot wort.

<strong>AdditionSchedule</strong> is a JSON object with the following properties:

| Property | Required? | Type | Description |
| -------- | --------- | ---- | ----------- |
| stage | ✅ | Enum:<br>&nbsp;∙ `add_to_mash`<br>&nbsp;∙ `add_to_boil`<br>&nbsp;∙ `add_to_fermentation`<br>&nbsp;∙ `add_to_package` | Differentiates the specific process type when this ingredient addition is used.  Note that `add_to_package` is used, for example, for priming sugar added when beer is bottled. |
| time |  | [Measurement::Time](./Measurement.md#time) | What time during a process step is added, eg a value of 2 days for a dry hop addition would be added 2 days into the fermentation step.  NOTE that, when `stage` is `add_to_boil`, this is time *before* the *end* of the step (or, if no step is specified, of the boil proper -- ie excluding any post-boil steps, as explained above).  For other values of `stage`, this is time *after* the *start* of the step (or of the process if no step is specified).  If none of `time`, `specific_gravity` and `pH` is set, the addition is made at the start of the step (or of the process if no step is specified). |
| duration |  | [Measurement::Time](./Measurement.md#time) | How long an ingredient addition remains, if it is removed before the end of the `stage` in which it was added.  Eg a 2 day duration for a dry hop means to remove it after 2 days.  If this field is not set, the addition is assumed to remain until the end of the `stage`.<br /><br />Note that, for a boil addition, how long it is boiled for is given by `time`, not `duration`: eg a 40 minute boil addition has a `time` of 40 minutes.  So, BeerXML's TIME field (for a hop or misc addition) corresponds to `time` for a boil addition, but to `duration` for a dry hop. |
| specific_gravity |  | [Measurement::Gravity](./Measurement.md#gravity) | Used (as an alternative to `time`) to indicate when an addition is added based on a desired specific gravity.  Eg Add dry hop at when SG is 1.018. |
| pH |  | [Measurement::Acidity](./Measurement.md#acidity) | Used (as an alternative to `time`) to indicate when an addition is added based on a desired specific pH.  Eg Add brett when pH is 3.4. |
| step |  | `1 <= x ` | Used to indicate what step this ingredient timing addition is referencing.  Steps are numbered from 1.  Eg A value of 2 for add_to_fermentation would mean to add during the second fermentation step. |

## CultureRecipeAddition

Collects the attributes of each culture ingredient for use in a recipe.  (Unlike in BeerJSON, the `schedule` element is required, as it is for other additions.  For a culture pitched at the start of fermentation, it need only contain `"stage": "add_to_fermentation"`.)

<strong>CultureRecipeAddition</strong> is a JSON object with the following properties:

| Property | Required? | Type | Description |
| -------- | --------- | ---- | ----------- |
| culture_id | ✅ | [DotBeer::LocalId](./DotBeer.md#localid) | The Local ID of the culture in this addition.  (Obviously the culture in question must be in the "cultures" section of the same dotBeer file.) |
| schedule | ✅ | [AdditionSchedule](#additionschedule) | When the addition is made. |
| amount | ✅ | [Culture::CultureAmount](./Culture.md#cultureamount) | The quantity pitched: by volume for a liquid culture, by mass for a dry one, or by count for whole packets. |
| attenuation |  | [Measurement::PercentageNoMax](./Measurement.md#percentagenomax) | The expected, or measured apparent attenuation for a given culture in a given recipe.  In comparison to attenuation range, this is a single value.  (It can be more than 100% -- see `apparent_attenuation` on Recipe.) |
| times_cultured |  | `0 <= x ` | How many times this culture has been harvested and reused; 0 for fresh product from the producer. |
| cell_count_billions |  | `0 <= x ` | The total number of viable cells pitched, in billions, by this addition, whether directly from packets or from a starter.  This is not the number of cells per packet, which is `cells_per_packet_billions` on the culture.  Since this is the number of cells that are alive when pitched, it should not be adjusted for the age of the culture. |

## FermentableRecipeAddition

Collects the attributes of each fermentable ingredient for use in a recipe fermentable bill.

<strong>FermentableRecipeAddition</strong> is a JSON object with the following properties:

| Property | Required? | Type | Description |
| -------- | --------- | ---- | ----------- |
| fermentable_id | ✅ | [DotBeer::LocalId](./DotBeer.md#localid) | The Local ID of the fermentable in this addition.  (Obviously the fermentable in question must be in the "fermentables" section of the same dotBeer file.) |
| schedule | ✅ | [AdditionSchedule](#additionschedule) | When the addition is made. |
| amount | ✅ | [Fermentable::FermentableAmount](./Fermentable.md#fermentableamount) | The quantity added: by mass for a solid, or by volume for a liquid such as a syrup or juice. |

## HopRecipeAddition

Collects the attributes of each hop ingredient for use in a recipe hop bill.

<strong>HopRecipeAddition</strong> is a JSON object with the following properties:

| Property | Required? | Type | Description |
| -------- | --------- | ---- | ----------- |
| hop_id | ✅ | [DotBeer::LocalId](./DotBeer.md#localid) | The Local ID of the hop in this addition.  (Obviously the hop in question must be in the "hops" section of the same dotBeer file.) |
| schedule | ✅ | [AdditionSchedule](#additionschedule) | When the addition is made. |
| amount | ✅ | [Hop::HopAmount](./Hop.md#hopamount) | The quantity added: by mass for whole, pellet or powdered hops, or by volume for an extract. |

## MiscRecipeAddition

Collects the attributes of each miscellaneous ingredient for use in a recipe.

This includes water agents (ie miscs whose `misc_type` is `water agent` -- brewing salts and acids) added to the brewing water.  For these, see `water_treated_separately` in Recipe for how `schedule` says which water the addition goes into.

<strong>MiscRecipeAddition</strong> is a JSON object with the following properties:

| Property | Required? | Type | Description |
| -------- | --------- | ---- | ----------- |
| misc_id | ✅ | [DotBeer::LocalId](./DotBeer.md#localid) | The Local ID of the misc in this addition.  (Obviously the misc in question must be in the "miscs" section of the same dotBeer file.) |
| schedule | ✅ | [AdditionSchedule](#additionschedule) | When the addition is made. |
| amount | ✅ | [Misc::MiscAmount](./Misc.md#miscamount) | The quantity added: by mass, by volume, or by count for a countable item such as a tablet. |

## Instruction

Descriptive instruction for what to do at a particular point in a recipe.

<strong>Instruction</strong> is a JSON object with the following properties:

| Property | Required? | Type | Description |
| -------- | --------- | ---- | ----------- |
| name | ✅ | string | This is the title of the instruction, eg "Step 2: Heat water". |
| directions | ✅ | string | Detail of what to do at this step, eg "Bring 11.5 L of water to 68.0°C for upcoming infusions". |
| duration |  | [Measurement::Time](./Measurement.md#time) | Where the instruction involves adding something to the boil or holding the mash at a particular temperature, this field tells you how long that should be for.  Eg, if the instruction is "Add 11.5 L water at 68.0 °C to mash to bring it to 68.0 °C. Hold for 50 min." then this field would be `{"unit":"min","value":50}`. |

## WortClarity

How clear the wort is when it is transferred to the fermenter, judged by eye.  Cloudier wort, with more hop and malt particles, loses more of its bitterness compounds during fermentation.  (This is used, eg, by the SMPH model of IBUs.)

<strong>WortClarity</strong> is a ``string`` Enum:<br>&nbsp;∙ `very clear`<br>&nbsp;∙ `clear`<br>&nbsp;∙ `somewhat clear`<br>&nbsp;∙ `average`<br>&nbsp;∙ `somewhat cloudy`<br>&nbsp;∙ `cloudy`<br>&nbsp;∙ `very cloudy`<br>&nbsp;∙ `extremely cloudy`

**Possible Values:** `very clear` or `clear` or `somewhat clear` or `average` or `somewhat cloudy` or `cloudy` or `very cloudy` or `extremely cloudy`

## BrewLog

Record of a "brewday", ie of an individual brew of a recipe.  Note that:<br> • Fields beginning with "expected_" are values taken from the Recipe (either directly or by calculation)<br> • Fields beginning with "measured_" are supplied by the brewer for this batch -- eg measured OG and FG<br> • Fields beginning with "computed_" are derived from values supplied by the brewer -- eg ABV calculated from measured OG and FG<br> • Fields beginning with "forecast_" are interim values, derived from what the brewer has measured so far, until there is a "measured_" value -- eg OG forecast at the start of the boil<br>Strictly speaking, "expected_", "computed_" and "forecast_" fields are not needed because they can be derived from other information.  However, we include them because (a) a recipe might have been modified after a brewday and (b) some calculations (eg alcohol by volume) might be done differently by different programs.

<strong>BrewLog</strong> is a JSON object with the following properties:

| Property | Required? | Type | Since | Description |
| -------- | --------- | ---- | ----- | ----------- |
| batch_number | ✅ | string |  | The brewer's own unique identifier for this brew.  It can contain numbers and/or letters and/or symbols, so, "number" might seem a bit of a misnomer; nonetheless, it is the standard term for such an identifying code. |
| brew_date | ✅ | [Measurement::Date](./Measurement.md#date) |  | The date of the "brewday" |
| expected_pre_boil_gravity | ✅ | [Measurement::Gravity](./Measurement.md#gravity) |  | Expected (planned) pre-boil specific gravity, after adding any top-up water |
| expected_mash_final_temperature | ✅ | [Measurement::Temperature](./Measurement.md#temperature) |  | Expected (planned) final mash temperature (before any mash out) |
| expected_original_gravity | ✅ | [Measurement::Gravity](./Measurement.md#gravity) |  | Expected (planned) original (post-boil, pre-fermentation) specific gravity, after adding any top-up water |
| expected_volume_into_fv | ✅ | [Measurement::Volume](./Measurement.md#volume) |  | Expected (planned) volume of wort into fermentation vessel, including any top-up water |
| expected_final_gravity | ✅ | [Measurement::Gravity](./Measurement.md#gravity) |  | Expected (planned) final (post-fermentation) specific gravity |
| expected_alcohol_by_volume | ✅ | [Measurement::PercentageSimple](./Measurement.md#percentagesimple) |  | Expected alcohol by volume based on the recipe OG |
| expected_attenuation | ✅ | [Measurement::PercentageNoMax](./Measurement.md#percentagenomax) |  | Expected attenuation from the recipe |
| expected_efficiency | ✅ | [Measurement::PercentageSimple](./Measurement.md#percentagesimple) |  | Expected brewhouse efficiency from the recipe.  See `efficiency/brewhouse` in the recipe for the definition. |
| expected_boil_off | ✅ | [Measurement::Volume](./Measurement.md#volume) |  | Expected boil-off based on the equipment profile and the length of the boil |
| local_id |  | [DotBeer::LocalId](./DotBeer.md#localid) |  | The "local ID" that allows other objects in this file (eg stock use instances) to refer to this brew log. |
| ferment_date |  | [Measurement::Date](./Measurement.md#date) |  | The date fermentation was deemed finished and final gravity readings were taken |
| notes |  | string |  |  |
| measured_pre_boil_gravity |  | [Measurement::Gravity](./Measurement.md#gravity) |  | Actual (measured) pre-boil specific gravity, after adding any top-up water |
| expected_pre_boil_volume |  | [Measurement::Volume](./Measurement.md#volume) |  | Expected (planned) volume of wort in the kettle at the start of the boil, including any top-up water |
| measured_pre_boil_volume |  | [Measurement::Volume](./Measurement.md#volume) |  | Actual (measured) volume of wort in the kettle at the start of the boil, including any top-up water |
| expected_top_up_pre_boil |  | [Measurement::Volume](./Measurement.md#volume) | 1.3.0 | Expected (planned) volume of water added after the mash (if any) and before the boil.  It is included in the pre-boil volume.  If absent, no top-up water was planned at this stage. |
| measured_top_up_pre_boil |  | [Measurement::Volume](./Measurement.md#volume) | 1.3.0 | Actual (measured) volume of water added after the mash (if any) and before the boil.  It is included in the pre-boil volume.  If absent, it was not recorded whether any water was added at this stage. |
| expected_strike_temperature |  | [Measurement::Temperature](./Measurement.md#temperature) |  | Expected (planned) strike water temperature (ie water temperature immediately prior to adding grains at mash start) |
| measured_strike_temperature |  | [Measurement::Temperature](./Measurement.md#temperature) |  | Actual (measured) strike water temperature (ie water temperature immediately prior to adding grains at mash start) |
| measured_mash_final_temperature |  | [Measurement::Temperature](./Measurement.md#temperature) |  | Actual (measured) final mash temperature (before any mash out) |
| forecast_original_gravity |  | [Measurement::Gravity](./Measurement.md#gravity) | 1.3.0 | The original (post-boil, pre-fermentation) specific gravity to expect given the measured volume and gravity of the wort before the boil, and the amount of any top-up water added after it.  (Compare `expected_original_gravity`, which is from the recipe, and so does not depend on how the mash went.) |
| measured_original_gravity |  | [Measurement::Gravity](./Measurement.md#gravity) |  | Actual (measured) original (post-boil, pre-fermentation) specific gravity, after adding any top-up water |
| measured_post_boil_volume |  | [Measurement::Volume](./Measurement.md#volume) |  | Actual (measured) volume of wort in kettle after boil |
| expected_top_up_pre_fermentation |  | [Measurement::Volume](./Measurement.md#volume) | 1.3.0 | Expected (planned) volume of water added after the boil and before fermentation.  It is included in the volume into the fermentation vessel, but not in the post-boil volume (which is what is in the kettle).  If absent, no top-up water was planned at this stage. |
| measured_top_up_pre_fermentation |  | [Measurement::Volume](./Measurement.md#volume) | 1.3.0 | Actual (measured) volume of water added after the boil and before fermentation.  It is included in the volume into the fermentation vessel, but not in the post-boil volume (which is what is in the kettle).  If absent, it was not recorded whether any water was added at this stage. |
| measured_volume_into_fv |  | [Measurement::Volume](./Measurement.md#volume) |  | Actual (measured) volume of wort into fermentation vessel, including any top-up water |
| measured_wort_clarity |  | [WortClarity](#wortclarity) | 1.1.0 | Actual clarity of the wort when it was transferred to the fermenter, as assessed by eye.  See `WortClarity` for details. |
| measured_pitch_temperature |  | [Measurement::Temperature](./Measurement.md#temperature) |  | Actual (measured) temperature of wort when yeast is pitched |
| measured_final_gravity |  | [Measurement::Gravity](./Measurement.md#gravity) |  | Actual (measured) final (post-fermentation) specific gravity |
| measured_final_volume |  | [Measurement::Volume](./Measurement.md#volume) |  | Actual (measured) final (post-fermentation) volume |
| computed_alcohol_by_volume |  | [Measurement::PercentageSimple](./Measurement.md#percentagesimple) |  | Actual alcohol by volume based on "original" and "final" gravity readings |
| computed_attenuation |  | [Measurement::PercentageNoMax](./Measurement.md#percentagenomax) |  | Actual attenuation based on gravity readings |
| computed_efficiency |  | [Measurement::PercentageNoMax](./Measurement.md#percentagenomax) |  | Actual brewhouse efficiency based on gravity readings.  See `efficiency/brewhouse` in the recipe for the definition.  In particular, sugar from extracts etc is excluded.  (Before version 1.3.0, this was not clear, and it was typically included.)  A value of 0 means that the efficiency is not known, or that it isn't meaningful because most or all of the sugar comes from extracts etc.  (This can be more than 100% if, eg, there is an error in measuring gravity or volume.) |
| computed_pre_boil_efficiency |  | [Measurement::PercentageNoMax](./Measurement.md#percentagenomax) |  | Actual grain to kettle efficiency (also often called mash efficiency), ie the percentage of the grain's potential sugar that is in the kettle at the start of the boil.  This is the same as brewhouse efficiency, except that it doesn't include what gets left behind in the kettle.  (As with `computed_efficiency`, sugar from extracts etc is excluded, 0 means "not known" or "not meaningful", and the value can be more than 100%.) |



---

Documentation generated from the [dotBeer schema](https://github.com/Brewken/DotBeer/tree/main/schema) (v1.3.0) on 2027-01-01 at 10:02:47+0100.
