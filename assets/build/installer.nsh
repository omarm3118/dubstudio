; Replacing or removing DubStudio clears the program folder directly. The default moves every file to the Temp folder first,
; which is slow and fails where moves into Temp are blocked. Projects are kept in the data folder and are not touched.
!macro customRemoveFiles
  SetOutPath $TEMP
  RMDir /r "$INSTDIR"
!macroend
