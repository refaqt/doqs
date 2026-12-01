// Copy to <module>/architecture/configurations.sysml: the brand choices of a
// module, and the named configurations that pick one variant per choice.
// Each configuration name matches a [[configuration]] entry in okh.toml.
// Not yet tested in SysON: see doqs/docs/syson.md.
package CompactStageConfigurations {
    private import CompactStage::*;
    private import LinearGuideRole::*;
    private import LinearGuideRoleRealisations::*;

    part def ConfigurableStage :> CompactStage {
        variation part guide : LinearGuide {
            variant part hiwin : HiwinQe15Guide;
            variant part thk : ThkSsr15xvGuide;
        }
    }

    part stageHiwin : ConfigurableStage {
        part :>> guide = guide::hiwin;
    }
    part stageThk : ConfigurableStage {
        part :>> guide = guide::thk;
    }
}
