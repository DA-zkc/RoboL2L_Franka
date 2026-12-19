# Sources and notices

The Franka and ARX experiment desks use the RoboL2L Studio layout and terminology. The Franka shell and base styles were adapted from DA-zkc/RoboL2L_ARX, interface revision `4a1a699`. Device, safety and experiment procedures are specific to this deployment.

- [Lucide icons](studio/static/assets/lucide-LICENSE.txt) and [Manrope](studio/static/assets/manrope-LICENSE.txt) retain their bundled notices.
- The ASPIRE-derived public API and executor retain their [license](cap_harness/LICENSE) and [notice](cap_harness/NOTICE). See [deployment provenance](robol2l_deploy/provenance.json) and the [upstream license](robol2l_deploy/UPSTREAM-LICENSE).
- Franka geometry retains its [model license](robol2l_deploy/platforms/franka/cap/models/LICENSE). Device SDKs, model services and weights are external dependencies with their own terms.

These notices do not assign a new repository-wide license. Hardware commissioning, deployment and access credentials are separate from source distribution.

The optional archive viewer for earlier Runtime versions uses JSZip 3.10.1 under the [MIT license](studio/static/assets/jszip-LICENSE.txt). It runs in the browser and reads only the selected experiment export.
