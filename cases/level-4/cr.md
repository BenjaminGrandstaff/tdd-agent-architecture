# Add feet as a length unit

Models can give lengths in millimeters, centimeters, meters and inches, but not feet,
which some imported US drawings use. Add `Foot` to `LengthUnit`: one foot is 304.8 mm.
In documents it is written `"foot"`, like the other units' snake-case names, and
drawings label it `ft`, as they label inches `in`.

This changes the document schema, so like every schema change it needs the next schema
version.
